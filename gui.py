"""
gui.py - SAWAARI desktop app (CustomTkinter UI + live route map).
Run with:   python gui.py

Uses the SAME MySQL database (cab_management) as the console version sawaari.py,
and maps_helper.py for place search and road routes.

Install once:
    python -m pip install customtkinter tkintermapview mysql-connector-python requests folium pillow

How the screens work:
    App (the window) shows ONE view at a time: LoginView, or MainView (sidebar + pages).
    MainView builds a page by calling one of the page classes (BookPage, RidesPage, ...).
    Map searches run in a background thread so the window never freezes; results are
    handed back to the main thread through a queue (Tkinter isn't thread-safe).
"""

import csv
import gc
import queue
import webbrowser
import random
import threading
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
import mysql.connector as ms
import requests

import assets  # all pictures are drawn in code (cars, scooters, banners)
import maps_helper as mh
import receipts  # payment receipts: saved as HTML and emailed

try:
    import tkintermapview  # map inside the window
except ImportError:
    tkintermapview = None  # app still works; map opens in the browser instead

# ---------------- Settings ----------------
try:  # your MySQL password lives in db_settings.py, which is NOT uploaded to GitHub (see .gitignore)
    from db_settings import DB_PASSWORD
except ImportError:
    DB_PASSWORD = ""  # copy db_settings.example.py to db_settings.py and put your password there
ADMIN_USER, ADMIN_PASS = "admin", "cbsym2025"
RATE_PER_KM = {"car": 10, "bike": 6}    # Rs per km: cabs Rs 10, two-wheelers cheaper at Rs 6
GST = 0.05
OFFERS = {1: ("New Year", 0.25), 4: ("Vishu", 0.25), 7: ("Onam", 0.5), 8: ("Onam", 0.5),
          10: ("Navratri", 0.15), 11: ("Navratri", 0.15), 12: ("Christmas", 0.5)}
PAY_METHODS = ["UPI", "Cash", "Debit/Credit card", "Net Banking"]

# ---------------- Look & feel ----------------
ACCENT, ACCENT_HOVER = "#FFC107", "#FFB300"   # Sawaari yellow
SIDEBAR, CARD, MUTED = "#111111", "#303030", "#A0A0A0"
# Segmented buttons: dark text on yellow (selected) / light grey (unselected) so both are readable
SEGMENT = dict(selected_color=ACCENT, selected_hover_color=ACCENT_HOVER, unselected_color="#BDBDBD",
               unselected_hover_color="#D6D6D6", text_color="#111111")
TABS = dict(segmented_button_selected_color=ACCENT, segmented_button_selected_hover_color=ACCENT_HOVER,
            segmented_button_unselected_color="#BDBDBD", segmented_button_unselected_hover_color="#D6D6D6",
            text_color="#111111")
GREEN, AMBER, RED = "#22C55E", "#F59E0B", "#EF4444"
ESRI_STREET = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"
KOCHI = (9.9816, 76.2999)
STAT_COLOURS = ["#7C3AED", "#0EA5E9", "#F97316", "#EC4899"]      # purple, sky, orange, pink
BANNERS = {                                                        # page header gradients
    "book": ("#FF8A00", "#E52E71"), "rides": ("#7F00FF", "#3A86FF"), "profile": ("#11998E", "#0575E6"),
    "driver": ("#FC4A1A", "#F7B733"), "vehicles": ("#2193B0", "#6DD5ED"), "admin": ("#8E2DE2", "#4A00E0"),
    "fleet": ("#0F2027", "#2C5364"), "bookings": ("#EC008C", "#FC6767"),
}

ctk.set_appearance_mode("dark")


# =====================================================================
# Database + business logic (same rules as the console and web versions)
# =====================================================================
def run(sql, params=(), fetch=None):
    """Run one SQL statement. fetch='one'/'all' returns rows; otherwise commits and returns rowcount.
    %s placeholders keep user input out of the SQL text (protects against SQL injection)."""
    conn = ms.connect(host="localhost", user="root", passwd=DB_PASSWORD, database="cab_management")
    try:
        cur = conn.cursor(buffered=True)
        cur.execute(sql, params)
        if fetch == "one":
            return cur.fetchone()
        if fetch == "all":
            return cur.fetchall()
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def ensure_email_columns():
    """Upgrade the database the first time this version runs:
    - 'email' column on customers, driver and two_wheel (for receipts and notifications)
    - 'status' column on bookings: pending -> accepted / declined by the driver."""
    for table in ("customers", "driver", "two_wheel"):
        try:
            run(f"SELECT email FROM {table} LIMIT 1", fetch="all")
        except Exception:  # noqa: BLE001 - column missing
            run(f"ALTER TABLE {table} ADD COLUMN email VARCHAR(60)")
    for table in ("booked", "booked_two"):
        try:
            run(f"SELECT status FROM {table} LIMIT 1", fetch="all")
        except Exception:  # noqa: BLE001 - column missing
            run(f"ALTER TABLE {table} ADD COLUMN status VARCHAR(12) DEFAULT 'pending'")
            run(f"UPDATE {table} SET status = 'accepted'")  # bookings made before this feature count as accepted


def valid_email(address):
    return not address or ("@" in address and "." in address.split("@")[-1] and len(address) <= 60)


def new_id(table, column, make):
    """Random id that isn't already used in table.column."""
    while True:
        candidate = make()
        if run(f"SELECT 1 FROM {table} WHERE {column} = %s", (candidate,), "one") is None:
            return candidate


def new_pid():
    """Booking/payment id like 'P48213', unique across car and bike bookings."""
    while True:
        pid = "P" + str(random.randint(10000, 99999))
        if not run("SELECT 1 FROM booked WHERE pid=%s UNION SELECT 1 FROM booked_two WHERE pid=%s",
                   (pid, pid), "all"):
            return pid


def current_offer():
    return OFFERS.get(datetime.now().month, ("No offer", 0))


def fare(km, kind):
    """Base fare, festival discount, then 5% GST (same order as the original bill)."""
    base = float(km) * RATE_PER_KM[kind]
    offer, disc = current_offer()
    after_disc = base - base * disc
    return {"base": base, "offer": offer, "disc": disc, "discount_amt": base * disc,
            "gst_amt": after_disc * GST, "total": round(after_disc * (1 + GST), 2)}


def fare_text(f):
    return (f"Base fare: ₹{f['base']:.2f}\n"
            f"{f['offer']} discount ({int(f['disc'] * 100)}%): -₹{f['discount_amt']:.2f}\n"
            f"GST (5%): +₹{f['gst_amt']:.2f}\n"
            f"Total: ₹{f['total']:.2f}")


def short_name(place):
    """'Lulu Mall, Edappally, Kochi, Kerala' -> 'Lulu Mall, Edappally' (fits the DB column)."""
    return ", ".join(part.strip() for part in place[2].split(",")[:2])[:100]


_search_cache = {}


def search(query):
    """Place search with a small cache so repeated searches don't hit the map server again."""
    key = query.lower().strip()
    if key not in _search_cache:
        _search_cache[key] = mh.search_place(f"{query}, {mh.CITY_HINT}") or mh.search_place(query)
    return _search_cache[key]


# =====================================================================
# Small UI building blocks
# =====================================================================
def heading(parent, text, sub=None):
    ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=26, weight="bold")).pack(anchor="w")
    if sub:
        ctk.CTkLabel(parent, text=sub, text_color=MUTED, font=ctk.CTkFont(size=14)).pack(anchor="w", pady=(0, 14))


def picture(pil_image, size):
    """Wrap a Pillow image for CustomTkinter (it handles high-DPI scaling)."""
    return ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=size)


def screen_size(widget):
    """Usable screen size in CustomTkinter units (i.e. after Windows display scaling)."""
    try:
        scale = ctk.ScalingTracker.get_widget_scaling(widget)
    except Exception:  # noqa: BLE001
        scale = 1.0
    return widget.winfo_screenwidth() / scale, widget.winfo_screenheight() / scale


def is_small_screen(widget):
    return screen_size(widget)[1] < 720  # e.g. 1366x768 at 125% scaling = 614 tall


def banner(parent, title, subtitle, theme, art="car", height=118):
    """Colourful gradient header with a vehicle illustration (sized to fit the screen)."""
    c1, c2 = BANNERS[theme]
    width = int(min(920, screen_size(parent)[0] - 300))  # screen minus sidebar and padding
    if is_small_screen(parent):
        height = min(height, 84)
    img = assets.banner(title, subtitle, c1, c2, art, width, height)
    label = ctk.CTkLabel(parent, text="", image=picture(img, (width, height)))
    label.pack(anchor="w", pady=(0, 14))
    return label


def vehicle_picture(kind, colour, width):
    img = assets.vehicle(kind, colour, width * 2)  # 2x for sharpness
    return picture(img, (width, img.height // 2))


def accent_button(parent, text, command, **kw):
    kw.setdefault("height", 40)
    return ctk.CTkButton(parent, text=text, command=command, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                         text_color="#111111", font=ctk.CTkFont(size=14, weight="bold"), corner_radius=10, **kw)


def ghost_button(parent, text, command, color=MUTED, **kw):
    kw.setdefault("height", 36)
    return ctk.CTkButton(parent, text=text, command=command, fg_color="transparent", border_width=1,
                         border_color=color, text_color=color, hover_color="#333333", corner_radius=10, **kw)


def stat_card(parent, label, value, column):
    colour = STAT_COLOURS[column % len(STAT_COLOURS)]
    card = ctk.CTkFrame(parent, fg_color=colour, corner_radius=16)
    card.grid(row=0, column=column, padx=6, sticky="nsew")
    parent.grid_columnconfigure(column, weight=1)
    value_label = ctk.CTkLabel(card, text=value, font=ctk.CTkFont(size=28, weight="bold"), text_color="white")
    value_label.pack(anchor="w", padx=18, pady=(16, 0))
    ctk.CTkLabel(card, text=label.upper(), text_color="#F3F4F6",
                 font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=18, pady=(0, 16))
    return value_label


def labeled_entry(parent, label, value="", show=None, width=320):
    ctk.CTkLabel(parent, text=label, text_color=MUTED).pack(anchor="w", pady=(8, 2))
    entry = ctk.CTkEntry(parent, width=width, height=38, show=show, corner_radius=10)
    entry.insert(0, value or "")
    entry.pack(anchor="w")
    return entry


def make_table(parent, columns, rows, height=8):
    """A dark-themed table (ttk.Treeview) with a scrollbar."""
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    frame.pack(fill="both", expand=True, pady=(4, 10))
    tree = ttk.Treeview(frame, columns=columns, show="headings", height=height, style="Sawaari.Treeview")
    for col in columns:
        tree.heading(col, text=col)
        tree.column(col, width=120, anchor="w")
    for row in rows:
        tree.insert("", "end", values=[str(v) for v in row])
    bar = ctk.CTkScrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    tree.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    return tree


# =====================================================================
# The window
# =====================================================================
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Sawaari - Cab & Bike Booking")
        # Sizes here get multiplied by Windows display scaling (e.g. 125%), so keep them small enough
        # for a 1366x768 laptop: 540 x 1.25 = 675 px tall, which fits above the taskbar.
        self.geometry("1180x620")
        self.minsize(900, 540)
        self.after(50, self._maximise)  # fill the screen so nothing is cut off on smaller laptops
        self._jobs = queue.Queue()
        # Tkinter objects (fonts, images) may only be deleted on the main thread. If Python's
        # automatic garbage collector ran inside a background thread, it could delete one there
        # and freeze that thread forever. So: automatic collection off, collect here every 5 s.
        gc.disable()
        self._ticks = 0
        self.after(100, self._poll_jobs)

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Sawaari.Treeview", background=CARD, fieldbackground=CARD, foreground="white",
                        rowheight=30, borderwidth=0, font=("Segoe UI", 11))
        style.configure("Sawaari.Treeview.Heading", background="#333333", foreground=ACCENT,
                        font=("Segoe UI", 11, "bold"), borderwidth=0)
        style.map("Sawaari.Treeview", background=[("selected", "#4a3b00")])

        self.view = None
        self.show_login()

    def _maximise(self):
        try:
            self.state("zoomed")  # Windows
        except Exception:  # noqa: BLE001 - other systems
            self.attributes("-zoomed", True)

    # --- background work: run slow network calls off the main thread ---
    def in_background(self, work, done, fail=None):
        def runner():
            try:
                result = work()
                self._jobs.put(lambda: done(result))
            except Exception as e:  # noqa: BLE001 - show any failure to the user
                self._jobs.put(lambda e=e: (fail or self._default_fail)(e))
        threading.Thread(target=runner, daemon=True).start()

    def _poll_jobs(self):
        try:
            while not self._jobs.empty():
                try:
                    self._jobs.get()()
                except Exception as e:  # noqa: BLE001 - one bad callback must not stop the loop
                    print("Background task error:", e)
        finally:
            self._ticks += 1
            if self._ticks % 50 == 0:  # every ~5 seconds, on the main thread
                gc.collect()
            self.after(100, self._poll_jobs)  # always keep checking

    @staticmethod
    def _default_fail(error):
        messagebox.showerror("Sawaari", f"Something went wrong:\n{error}")

    # --- switching views ---
    def _swap(self, view_class, *args):
        if self.view is not None:
            self.view.destroy()
        self.view = view_class(self, *args)
        self.view.pack(fill="both", expand=True)

    def show_login(self):
        self._swap(LoginView)

    def login(self, user):
        self._swap(MainView, user)


# =====================================================================
# Login / signup
# =====================================================================
class LoginView(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=5)
        self.grid_columnconfigure(1, weight=4)
        self.grid_rowconfigure(0, weight=1)

        # Left: brand panel
        brand = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0)
        brand.grid(row=0, column=0, sticky="nsew")
        inner = ctk.CTkFrame(brand, fg_color="transparent")
        inner.place(relx=0.12, rely=0.5, anchor="w")
        title_row = ctk.CTkFrame(inner, fg_color="transparent")
        title_row.pack(anchor="w")
        ctk.CTkLabel(title_row, text="", image=picture(assets.logo(112), (56, 56))).pack(side="left", padx=(0, 14))
        ctk.CTkLabel(title_row, text="SAWAARI", text_color=ACCENT,
                     font=ctk.CTkFont(size=54, weight="bold")).pack(side="left")
        ctk.CTkLabel(inner, text="Cab & bike booking with live maps", font=ctk.CTkFont(size=20)).pack(anchor="w", pady=(2, 14))
        ctk.CTkLabel(inner, text="", image=picture(assets.hero_scene(), (520, 306))).pack(anchor="w")
        features = ctk.CTkFrame(inner, fg_color="transparent")
        features.pack(anchor="w", pady=(14, 0))
        for i, line in enumerate(["●  Any pickup, any destination", "●  Real road distance & route map",
                                  "●  Cabs and bikes / scooters", "●  Festival offers & GST-clear fares"]):
            ctk.CTkLabel(features, text=line, text_color="#D1D5DB", font=ctk.CTkFont(size=14)).grid(
                row=i // 2, column=i % 2, sticky="w", padx=(0, 28), pady=2)
        offer, disc = current_offer()
        if disc:
            ctk.CTkLabel(inner, text=f"  {offer} offer: {int(disc * 100)}% off every ride  ", fg_color=ACCENT,
                         text_color="#111111", corner_radius=8,
                         font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", pady=(16, 0), ipady=4)

        # Right: login form
        form = ctk.CTkFrame(self, fg_color="transparent")
        form.grid(row=0, column=1, sticky="nsew")
        box = ctk.CTkFrame(form, fg_color="transparent")
        box.place(relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(box, text="Welcome back", font=ctk.CTkFont(size=30, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(box, text="Log in to continue", text_color=MUTED).pack(anchor="w", pady=(0, 16))

        self.role = ctk.CTkSegmentedButton(box, values=["Customer", "Driver", "Admin"], command=self._role_changed,
                                           height=36, width=340, **SEGMENT)
        self.role.set("Customer")
        self.role.pack(anchor="w", pady=(0, 6))

        self.user_label = ctk.CTkLabel(box, text="Username", text_color=MUTED)
        self.user_label.pack(anchor="w", pady=(10, 2))
        self.username = ctk.CTkEntry(box, width=340, height=40, corner_radius=10)
        self.username.pack(anchor="w")
        ctk.CTkLabel(box, text="Password", text_color=MUTED).pack(anchor="w", pady=(10, 2))
        self.password = ctk.CTkEntry(box, width=340, height=40, show="•", corner_radius=10)
        self.password.pack(anchor="w")

        accent_button(box, "Log in", self.do_login, width=340).pack(anchor="w", pady=(20, 8))
        self.signup_btn = ghost_button(box, "New here? Create an account", self.open_signup, width=340)
        self.signup_btn.pack(anchor="w")

        self.username.focus_set()
        app.bind("<Return>", lambda e: self.do_login())

    def _role_changed(self, role):
        self.user_label.configure(text="Vehicle registration no." if role == "Driver" else "Username")
        self.signup_btn.configure(state="disabled" if role == "Admin" else "normal")

    def do_login(self):
        role, u, p = self.role.get(), self.username.get().strip(), self.password.get()
        if role == "Customer":
            row = run("SELECT uid, name FROM customers WHERE username=%s AND passwd=%s", (u, p), "one")
            user = row and {"role": "customer", "id": row[0], "name": row[1]}
        elif role == "Driver":
            row = run("SELECT drid, dname, rno FROM driver WHERE rno=%s AND passwd=%s", (u.upper(), p), "one")
            user = row and {"role": "driver", "id": row[0], "name": row[1], "rno": row[2]}
        else:
            user = {"role": "admin", "id": "admin", "name": "Admin"} if (u, p) == (ADMIN_USER, ADMIN_PASS) else None
        if not user:
            messagebox.showerror("Login", "Wrong username or password.")
            return
        self.app.unbind("<Return>")
        self.app.login(user)

    def open_signup(self):
        SignupDialog(self.app, self.role.get())


class SignupDialog(ctk.CTkToplevel):
    def __init__(self, app, role):
        super().__init__(app)
        self.role = role
        self.title(f"Sawaari - {role} sign up")
        self.geometry("420x600")
        self.resizable(False, False)
        self.transient(app)
        self.after(150, self.grab_set)  # keep focus on this window
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=30, pady=20)
        heading(body, "Create account" if role == "Customer" else "Join as a driver")
        self.name = labeled_entry(body, "Full name", width=360)
        if role == "Customer":
            self.username = labeled_entry(body, "Choose a username", width=360)
        else:
            self.username = labeled_entry(body, "Vehicle registration no. (e.g. KL07AB1234)", width=360)
        self.phone = labeled_entry(body, "Phone number", width=360)
        self.email = labeled_entry(body, "Email (for receipts, optional)", width=360)
        self.password = labeled_entry(body, "Choose a password", show="•", width=360)
        accent_button(body, "Sign up", self.submit, width=360).pack(anchor="w", pady=(22, 0))

    def submit(self):
        name, uname = self.name.get().strip(), self.username.get().strip()
        phone, pw, email = self.phone.get().strip(), self.password.get(), self.email.get().strip()
        if not valid_email(email):
            messagebox.showerror("Sign up", "That email address doesn't look right.", parent=self)
            return
        if not all([name, uname, phone, pw]):
            messagebox.showerror("Sign up", "Please fill in all fields.", parent=self)
            return
        if len(name) > 30 or len(uname) > 30 or len(phone) > 15 or len(pw) > 30:
            messagebox.showerror("Sign up", "One of the fields is too long.", parent=self)
            return
        if self.role == "Customer":
            if run("SELECT 1 FROM customers WHERE username=%s", (uname,), "one"):
                messagebox.showerror("Sign up", "That username is taken.", parent=self)
                return
            uid = new_id("customers", "uid", lambda: str(random.randint(1000, 9999)))
            run("INSERT INTO customers (uid, name, username, passwd, uphone, email) VALUES (%s,%s,%s,%s,%s,%s)",
                (uid, name, uname, pw, phone, email or None))
            messagebox.showinfo("Sign up", f"Account created! Your user id is {uid}.\nLog in with '{uname}'.", parent=self)
        else:
            rno = uname.upper()
            if run("SELECT 1 FROM driver WHERE rno=%s", (rno,), "one"):
                messagebox.showerror("Sign up", "A driver with that registration number exists.", parent=self)
                return
            drid = new_id("driver", "drid", lambda: str(random.randint(1000, 9999)))
            run("INSERT INTO driver (drid, dname, dphone, rno, passwd, email) VALUES (%s,%s,%s,%s,%s,%s)",
                (drid, name, phone, rno, pw, email or None))
            messagebox.showinfo("Sign up", f"Welcome! Your driver id is {drid}.\nLog in, then add your car.", parent=self)
        self.destroy()


# =====================================================================
# Main view: sidebar + page area
# =====================================================================
class MainView(ctk.CTkFrame):
    def __init__(self, app, user):
        super().__init__(app, fg_color="transparent")
        self.app, self.user = app, user
        self.pages = {
            "customer": {"Book a ride": BookPage, "My rides": RidesPage, "Profile": ProfilePage},
            "driver": {"Dashboard": DriverDashboard, "My vehicles": DriverVehicles, "Profile": ProfilePage},
            "admin": {"Overview": AdminOverview, "Fleet": AdminFleet, "Bookings": AdminBookings},
        }[user["role"]]

        sidebar = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0, width=230)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        brand_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_row.pack(anchor="w", padx=20, pady=(24, 2))
        ctk.CTkLabel(brand_row, text="", image=picture(assets.logo(80), (40, 40))).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(brand_row, text="SAWAARI", text_color=ACCENT,
                     font=ctk.CTkFont(size=26, weight="bold")).pack(side="left")
        ctk.CTkLabel(sidebar, text=f"{user['name']}  ·  {user['role']}", text_color=MUTED).pack(anchor="w", padx=22)

        self.nav = {}
        nav_box = ctk.CTkFrame(sidebar, fg_color="transparent")
        nav_box.pack(fill="x", padx=14, pady=26)
        for name in self.pages:
            btn = ctk.CTkButton(nav_box, text=name, anchor="w", height=42, corner_radius=10,
                                fg_color="transparent", hover_color="#2a2a2a", text_color="white",
                                font=ctk.CTkFont(size=15), command=lambda n=name: self.show(n))
            btn.pack(fill="x", pady=3)
            self.nav[name] = btn
        ghost_button(sidebar, "Log out", self.logout).pack(side="bottom", fill="x", padx=14, pady=20)

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.pack(side="left", fill="both", expand=True, padx=28, pady=22)
        self.current = None
        self.show(next(iter(self.pages)))
        if user["role"] == "customer":
            self.after(400, self.check_declined)  # once the window has drawn

    def show(self, name):
        for n, btn in self.nav.items():  # highlight the active page
            btn.configure(fg_color=ACCENT if n == name else "transparent",
                          text_color="#111111" if n == name else "white",
                          hover_color=ACCENT_HOVER if n == name else "#2a2a2a")
        for child in self.content.winfo_children():
            child.destroy()
        self.current = name
        self.pages[name](self.content, self).pack(fill="both", expand=True)

    def refresh(self):
        self.show(self.current)

    def rebook(self, kind, pid, pickup, dest):
        """Remove the declined booking and open 'Book a ride' with the same trip filled in and searched."""
        table = "booked" if kind == "car" else "booked_two"
        run(f"DELETE FROM {table} WHERE pid=%s AND uid=%s AND status='declined'", (pid, self.user["id"]))
        self.show("Book a ride")
        page = self.content.winfo_children()[0]
        page.prefill(kind, pickup, dest)

    def check_declined(self):
        """On customer login: offer to rebook the most recent declined ride."""
        rows = run("""SELECT 'car', pid, pickup, dest, date, time FROM booked WHERE uid=%s AND status='declined'
                      UNION ALL
                      SELECT 'bike', pid, pickup, dest, date, time FROM booked_two WHERE uid=%s AND status='declined'""",
                   (self.user["id"], self.user["id"]), "all")
        if not rows:
            return
        kind, pid, pickup, dest = sorted(rows, key=lambda r: (str(r[4]), str(r[5])))[-1][:4]
        more = f"\n\n(You have {len(rows)} declined rides - see 'My rides'.)" if len(rows) > 1 else ""
        if messagebox.askyesno("Ride declined", f"Sorry, your ride {pid} was declined:\n{pickup}  →  {dest}\n\n"
                                                f"Book another vehicle for the same trip now?{more}"):
            self.rebook(kind, pid, pickup, dest)

    def logout(self):
        self.app.show_login()


# =====================================================================
# Customer pages
# =====================================================================
class PlaceField(ctk.CTkFrame):
    """Search box + Search button + dropdown of matching places."""

    def __init__(self, parent, page, label, placeholder):
        super().__init__(parent, fg_color="transparent")
        self.page, self.results = page, []
        ctk.CTkLabel(self, text=label, text_color=MUTED).pack(anchor="w")
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x")
        self.entry = ctk.CTkEntry(row, placeholder_text=placeholder, height=38, corner_radius=10)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.do_search())
        self.button = ghost_button(row, "Search", self.do_search, color=ACCENT, width=90)
        self.button.pack(side="left", padx=(8, 0))
        self.choice = ctk.CTkOptionMenu(self, values=["Type a place and press Search"], height=34,
                                        dynamic_resizing=False, fg_color=CARD, button_color="#333333",
                                        button_hover_color="#444444", command=lambda _: page.on_places_changed())
        self.choice.pack(fill="x", pady=(6, 0))

    def do_search(self):
        query = self.entry.get().strip()
        if not query:
            return
        self.button.configure(state="disabled", text="...")
        self.page.app.in_background(lambda: search(query), self._got_results, self._failed)

    def _got_results(self, results):
        self.button.configure(state="normal", text="Search")
        self.results = results
        if not results:
            self.choice.configure(values=["No place found - try another name"])
            self.choice.set("No place found - try another name")
        else:
            names = [f"{i + 1}. {r[2][:70]}" for i, r in enumerate(results)]
            self.choice.configure(values=names)
            self.choice.set(names[0])
        self.page.on_places_changed()
        self.page.search_finished()

    def _failed(self, error):
        self.button.configure(state="normal", text="Search")
        self.page.auto_route = 0
        messagebox.showerror("Map search", "Couldn't reach the map service. Check your internet.")

    def selected(self):
        if not self.results:
            return None
        label = self.choice.get()
        index = int(label.split(".")[0]) - 1 if label[:1].isdigit() else 0
        return self.results[index]


class BookPage(ctk.CTkFrame):
    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        self.main, self.app, self.user = main, main.app, main.user
        self.trip = None        # (pickup, drop, km, minutes, points) once a route is found
        self.auto_route = 0     # >0 while 'Book another' waits for its 2 searches, then finds the route
        self.vehicle = ctk.StringVar()

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x")
        if is_small_screen(self):  # small laptop screen: plain title, more room for the map and rides
            ctk.CTkLabel(top, text="Where to today?", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w", pady=(0, 6))
        else:
            banner(top, "Where to today?", "Search two places, check the route and fare, then pick your ride.",
                   "book", "car", height=88)

        search_row = ctk.CTkFrame(self, fg_color="transparent")
        search_row.pack(fill="x")
        search_row.grid_columnconfigure((0, 1), weight=1)
        self.pickup = PlaceField(search_row, self, "Pickup", "e.g. Cochin Airport")
        self.pickup.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.drop = PlaceField(search_row, self, "Destination", "e.g. Lulu Mall")
        self.drop.grid(row=0, column=1, sticky="ew", padx=(10, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", pady=12)
        self.kind = ctk.CTkSegmentedButton(actions, values=["Cab", "Bike / Scooter"], command=lambda _: self.load_vehicles(),
                                           height=36, **SEGMENT)
        self.kind.set("Cab")
        self.kind.pack(side="left")
        self.route_btn = accent_button(actions, "Show route & fare", self.find_route, width=200)
        self.route_btn.pack(side="left", padx=12)
        ghost_button(actions, "Open map in browser", self.open_in_browser, width=180).pack(side="left")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        # Map (inside the window if tkintermapview is installed)
        if tkintermapview:
            # bg_color = the window's dark background (the map widget can't use "transparent")
            window_bg = ctk.ThemeManager.theme["CTk"]["fg_color"][1]
            self.map = tkintermapview.TkinterMapView(body, corner_radius=14, bg_color=window_bg)
            self.map.set_tile_server(ESRI_STREET, max_zoom=17)  # Esri: free, no key; detail up to zoom 17
            self.map.set_position(*KOCHI)
            self.map.set_zoom(11)
            self.map.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        else:
            self.map = None
            note = ctk.CTkFrame(body, fg_color=CARD, corner_radius=14)
            note.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
            ctk.CTkLabel(note, text="Install tkintermapview to see the map here.\n"
                                    "Use 'Open map in browser' meanwhile.", text_color=MUTED).place(relx=.5, rely=.5, anchor="center")

        # Right panel: trip details + vehicles + confirm
        panel = ctk.CTkFrame(body, fg_color=CARD, corner_radius=14)
        panel.grid(row=0, column=1, sticky="nsew")
        stats = ctk.CTkFrame(panel, fg_color="transparent")
        stats.pack(fill="x", padx=16, pady=(16, 6))
        self.km_label = self._stat(stats, "Distance", 0)
        self.time_label = self._stat(stats, "Time", 1)
        self.fare_label = self._stat(stats, "Fare", 2)
        self.breakdown = ctk.CTkLabel(panel, text="Search both places, then press 'Show route & fare'.",
                                      text_color=MUTED, justify="left", wraplength=380)
        self.breakdown.pack(anchor="w", padx=16, pady=(4, 8))
        # Confirm button is packed FIRST at the bottom, so it always stays visible on small screens;
        # the vehicle list then takes whatever space is left (and scrolls).
        self.confirm_btn = accent_button(panel, "Confirm booking", self.confirm, state="disabled", height=44)
        self.confirm_btn.pack(side="bottom", fill="x", padx=16, pady=14)
        self.hint = ctk.CTkLabel(panel, text="Find a route and pick a vehicle to confirm.", text_color=MUTED)
        self.hint.pack(side="bottom")
        ctk.CTkLabel(panel, text="Choose your ride", font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w", padx=16)
        self.vehicle_list = ctk.CTkScrollableFrame(panel, fg_color="transparent", height=90)
        self.vehicle_list.pack(fill="both", expand=True, padx=10, pady=4)
        self.load_vehicles()

    @staticmethod
    def _stat(parent, label, column):
        parent.grid_columnconfigure(column, weight=1)
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.grid(row=0, column=column, sticky="w")
        value = ctk.CTkLabel(box, text="-", text_color=ACCENT, font=ctk.CTkFont(size=22, weight="bold"))
        value.pack(anchor="w")
        ctk.CTkLabel(box, text=label, text_color=MUTED).pack(anchor="w")
        return value

    def kind_key(self):
        return "car" if self.kind.get() == "Cab" else "bike"

    def prefill(self, kind, pickup, dest):
        """Fill both places and search them (used by 'Book another')."""
        self.kind.set("Cab" if kind == "car" else "Bike / Scooter")
        self.load_vehicles()
        for field, text in ((self.pickup, pickup), (self.drop, dest)):
            field.entry.delete(0, "end")
            field.entry.insert(0, text)
            field.do_search()
        self.auto_route = 2
        self.breakdown.configure(text="Finding your previous trip...")

    def search_finished(self):
        """Called after each place search. After 'Book another', show the route once both are found."""
        if self.auto_route:
            self.auto_route -= 1
            if self.auto_route == 0 and self.pickup.selected() and self.drop.selected():
                self.find_route()

    def on_places_changed(self):
        """A new place was picked: the old route no longer applies."""
        self.trip = None
        self.confirm_btn.configure(state="disabled")
        self.hint.configure(text="Find a route and pick a vehicle to confirm.")

    def find_route(self):
        pickup, drop = self.pickup.selected(), self.drop.selected()
        if not (pickup and drop):
            messagebox.showinfo("Route", "Search and select both a pickup and a destination first.")
            return
        if pickup[:2] == drop[:2]:
            messagebox.showinfo("Route", "Pickup and destination are the same place.")
            return
        self.route_btn.configure(state="disabled", text="Finding route...")

        def done(result):
            km, minutes, points = result
            self.route_btn.configure(state="normal", text="Show route & fare")
            self.trip = (pickup, drop, km, minutes, points)
            self.draw_route()
            self.update_fare()

        def failed(error):
            self.route_btn.configure(state="normal", text="Show route & fare")
            messagebox.showerror("Route", f"Couldn't find a road route:\n{error}")

        self.app.in_background(lambda: mh.get_route(pickup, drop), done, failed)

    def draw_route(self):
        if not (self.map and self.trip):
            return
        pickup, drop, km, minutes, points = self.trip
        self.map.delete_all_marker()
        self.map.delete_all_path()
        step = max(1, len(points) // 300)  # fewer points = smoother drawing on slower laptops
        path = points[::step] + [points[-1]]
        self.map.set_path(path, color="#1E88E5", width=5)
        self.map.set_marker(*pickup[:2], text="Pickup", marker_color_circle="white",
                            marker_color_outside=GREEN, text_color="#111111")
        self.map.set_marker(*drop[:2], text="Destination", marker_color_circle="white",
                            marker_color_outside=RED, text_color="#111111")
        lats, lons = [p[0] for p in points], [p[1] for p in points]
        pad = 0.01
        self.map.fit_bounding_box((max(lats) + pad, min(lons) - pad), (min(lats) - pad, max(lons) + pad))

    def update_fare(self):
        if not self.trip:
            return
        km, minutes = self.trip[2], self.trip[3]
        f = fare(km, self.kind_key())
        self.km_label.configure(text=f"{km:.1f} km")
        self.time_label.configure(text=f"{minutes:.0f} min")
        self.fare_label.configure(text=f"₹{f['total']:.0f}")
        self.breakdown.configure(text=f"₹{f['base']:.0f} base  −₹{f['discount_amt']:.0f} {f['offer']}  "
                                      f"+₹{f['gst_amt']:.0f} GST  =  ₹{f['total']:.2f}")
        ready = bool(self.vehicle.get())
        self.confirm_btn.configure(state="normal" if ready else "disabled")
        self.hint.configure(text="Ready to book!" if ready else "Pick a vehicle above to confirm.")

    def load_vehicles(self):
        for child in self.vehicle_list.winfo_children():
            child.destroy()
        self.vehicle.set("")
        if self.kind_key() == "car":
            rows = run("""SELECT v.rno, v.vname, v.color, v.ac, d.dname, d.dphone
                          FROM vehicle v JOIN driver d ON d.rno = v.rno ORDER BY v.vname""", fetch="all")
            self.vehicles = {r[0]: (f"{r[1]}  ·  {r[2]}  ·  {r[3].upper()}\nDriver: {r[4]}", r[4], r[5]) for r in rows}
        else:
            rows = run("SELECT scid, bname, name, type, ftype, o_name, phone FROM two_wheel ORDER BY bname", fetch="all")
            self.vehicles = {r[0]: (f"{r[1]} {r[2]}  ·  {r[3]}  ·  {r[4]}\nOwner: {r[5]}", r[5], r[6]) for r in rows}
        if not rows:
            ctk.CTkLabel(self.vehicle_list, text="No vehicles available right now.", text_color=MUTED).pack(pady=10)
        self.vehicle_cards = {}
        for i, row in enumerate(rows):
            key, label = row[0], self.vehicles[row[0]][0]
            if self.kind_key() == "car":
                art, colour = "car", assets.colour_for(row[2])
            else:
                art, colour = ("scooter" if row[3] == "scooter" else "bike"), STAT_COLOURS[i % len(STAT_COLOURS)]
            card = ctk.CTkFrame(self.vehicle_list, fg_color="#3A3A3A", corner_radius=12, border_width=2,
                                border_color="#3A3A3A")
            card.pack(fill="x", pady=4, padx=4)
            radio = ctk.CTkRadioButton(card, text="", width=24, variable=self.vehicle, value=key,
                                       fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self.vehicle_chosen)
            radio.pack(side="left", padx=(10, 0))
            pic = ctk.CTkLabel(card, text="", image=vehicle_picture(art, colour, 86))
            pic.pack(side="left", padx=8, pady=6)
            text = ctk.CTkLabel(card, text=label, justify="left", anchor="w")
            text.pack(side="left", fill="x", expand=True)
            for widget in (card, pic, text):  # click anywhere on the card to choose it
                widget.bind("<Button-1>", lambda e, k=key: (self.vehicle.set(k), self.vehicle_chosen()))
            self.vehicle_cards[key] = card
        self.update_fare()

    def vehicle_chosen(self):
        for key, card in self.vehicle_cards.items():  # yellow border on the chosen card
            card.configure(border_color=ACCENT if key == self.vehicle.get() else "#3A3A3A")
        self.update_fare()

    def confirm(self):
        if not (self.trip and self.vehicle.get()):
            return
        pickup, drop, km, _, _ = self.trip
        kind, key = self.kind_key(), self.vehicle.get()
        pid = new_pid()
        if kind == "car":
            run("INSERT INTO booked (uid, rno, time, date, dest, pickup, pid, distance, status) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending')",
                (self.user["id"], key, datetime.now().strftime("%H:%M:%S"), date.today().isoformat(),
                 short_name(drop), short_name(pickup), pid, round(km, 1)))
            row = run("SELECT d.email, v.vname FROM driver d JOIN vehicle v ON v.rno = d.rno WHERE d.rno=%s",
                      (key,), "one") or (None, "Cab")
            driver_email, vehicle_text = row[0], f"{row[1]} ({key})"
        else:
            # Owner with a driver account accepts in the app; otherwise it's confirmed now (customer calls the owner)
            owner_phone = run("SELECT phone FROM two_wheel WHERE scid=%s", (key,), "one")[0]
            in_app = run("SELECT 1 FROM driver WHERE dphone=%s", (owner_phone,), "one") is not None
            run("INSERT INTO booked_two (uid, scid, time, date, dest, pickup, pid, distance, status) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (self.user["id"], key, datetime.now().strftime("%H:%M:%S"), date.today().isoformat(),
                 short_name(drop), short_name(pickup), pid, round(km, 1), "pending" if in_app else "accepted"))
            row = run("SELECT email, bname, name, rno FROM two_wheel WHERE scid=%s", (key,), "one") or (None, "", "", key)
            driver_email, vehicle_text = row[0], f"{row[1]} {row[2]} ({row[3]})"
        waiting = kind == "car" or in_app
        _, name, phone = self.vehicles[key]

        # email the driver/owner the trip details (in the background so the window doesn't freeze)
        customer, customer_phone = run("SELECT name, uphone FROM customers WHERE uid=%s", (self.user["id"],), "one")
        info = dict(pid=pid, kind=kind, pickup=short_name(pickup), dest=short_name(drop), km=f"{km:.1f}",
                    fare=fare(km, kind)["total"], customer=customer, customer_phone=customer_phone,
                    vehicle=vehicle_text, booked_at=datetime.now().strftime("%d %b %Y, %I:%M %p"))
        emailed = receipts.email_enabled() and bool(driver_email)
        if emailed:
            self.app.in_background(lambda: receipts.send_ride_request(info, driver_email), lambda sent: None,
                                   lambda e: messagebox.showerror("Email failed", f"Couldn't email {name}:\n{e}"))
        status_line = f"Waiting for {name} to accept." if waiting else f"Confirmed! Call {name} on {phone} to collect it."
        messagebox.showinfo("Ride requested!" if waiting else "Booked!",
                            f"Booking ID: {pid}\n\n{short_name(pickup)}  →  {short_name(drop)}\n\n{status_line}"
                            + ("\nThey've been emailed the trip details." if emailed else "")
                            + "\n\nCheck 'My rides' for the status.")
        self.main.show("My rides")

    def open_in_browser(self):
        if not self.trip:
            messagebox.showinfo("Map", "Find a route first.")
            return
        pickup, drop, km, minutes, points = self.trip
        mh.show_map(pickup, drop, points, km, minutes)


class RidesPage(ctk.CTkFrame):
    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        self.main, self.user = main, main.user
        banner(self, "My rides", "Pay for completed trips or cancel upcoming ones.", "rides", "scooter")
        cars = run("""SELECT b.pid, b.date, b.time, b.pickup, b.dest, b.distance, b.rno, d.dname, d.dphone,
                             (SELECT COUNT(*) FROM payment p WHERE p.pid = b.pid), b.status
                      FROM booked b LEFT JOIN driver d ON d.rno = b.rno
                      WHERE b.uid = %s ORDER BY b.date DESC, b.time DESC""", (self.user["id"],), "all")
        bikes = run("""SELECT b.pid, b.date, b.time, b.pickup, b.dest, b.distance, b.scid, t.o_name, t.phone,
                              (SELECT COUNT(*) FROM sc_payment p WHERE p.pid = b.pid), b.status
                       FROM booked_two b LEFT JOIN two_wheel t ON t.scid = b.scid
                       WHERE b.uid = %s ORDER BY b.date DESC, b.time DESC""", (self.user["id"],), "all")
        tabs = ctk.CTkTabview(self, **TABS)
        tabs.pack(fill="both", expand=True)
        for title, kind, rides in [(f"Cabs ({len(cars)})", "car", cars), (f"Bikes ({len(bikes)})", "bike", bikes)]:
            tab = tabs.add(title)
            scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
            scroll.pack(fill="both", expand=True)
            if not rides:
                ctk.CTkLabel(scroll, text="No rides yet. Book one from 'Book a ride'.", text_color=MUTED).pack(pady=20)
            for ride in rides:
                self.ride_card(scroll, kind, ride)

    def ride_card(self, parent, kind, ride):
        pid, day, tm, pickup, dest, km, vehicle, name, phone, paid, status = ride
        status = status or "accepted"
        f = fare(km, kind)
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14)
        card.pack(fill="x", pady=6, padx=4)
        art, colour = ("car", ACCENT) if kind == "car" else ("scooter", "#4FC3F7")
        ctk.CTkLabel(card, text="", image=vehicle_picture(art, colour, 80)).pack(side="left", padx=(14, 0), pady=10)
        left = ctk.CTkFrame(card, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=16, pady=12)
        ctk.CTkLabel(left, text=f"{pickup}  →  {dest}", font=ctk.CTkFont(size=15, weight="bold"),
                     anchor="w", justify="left").pack(anchor="w")
        ctk.CTkLabel(left, text=f"{day}  ·  {str(tm)[:5]}  ·  {float(km):.1f} km  ·  {vehicle}  ·  "
                                f"{name or 'N/A'} ({phone or '-'})  ·  ID {pid}",
                     text_color=MUTED, anchor="w").pack(anchor="w")

        badge = ctk.CTkFrame(card, fg_color="transparent")
        badge.pack(side="right", anchor="n", padx=16, pady=14)
        if paid:
            ctk.CTkLabel(badge, text="  PAID  ", fg_color=GREEN, text_color="#0b2e13", corner_radius=8,
                         font=ctk.CTkFont(weight="bold")).pack()
            ghost_button(left, "View receipt", lambda: self.view_receipt(pid), color=ACCENT,
                         width=130, height=30).pack(anchor="w", pady=(8, 0))
            return
        actions = ctk.CTkFrame(left, fg_color="transparent")  # buttons on their own row under the details
        actions.pack(anchor="w", pady=(10, 0))
        if status == "pending":
            ctk.CTkLabel(badge, text="  WAITING FOR DRIVER  ", fg_color="#3B82F6", text_color="white", corner_radius=8,
                         font=ctk.CTkFont(weight="bold")).pack()
            ctk.CTkLabel(actions, text="The driver hasn't accepted yet.", text_color=MUTED).pack(side="left", padx=(0, 10))
            ghost_button(actions, "Refresh", self.main.refresh, color=ACCENT, width=90, height=34).pack(side="left", padx=(0, 8))
            ghost_button(actions, "Cancel", lambda: self.cancel(kind, pid), color=RED, width=90, height=34).pack(side="left")
            return
        if status == "declined":
            ctk.CTkLabel(badge, text="  DECLINED  ", fg_color=RED, text_color="white", corner_radius=8,
                         font=ctk.CTkFont(weight="bold")).pack()
            ctk.CTkLabel(actions, text="The driver declined.", text_color=MUTED).pack(side="left", padx=(0, 10))
            accent_button(actions, "Book another " + ("cab" if kind == "car" else "bike"),
                          lambda: self.main.rebook(kind, pid, pickup, dest), width=150, height=34).pack(side="left", padx=(0, 8))
            ghost_button(actions, "Remove", lambda: self.cancel(kind, pid), color=MUTED, width=90, height=34).pack(side="left")
            return
        ctk.CTkLabel(badge, text="  ACCEPTED · UNPAID  ", fg_color=AMBER, text_color="#3b2600", corner_radius=8,
                     font=ctk.CTkFont(weight="bold")).pack()
        method = ctk.CTkOptionMenu(actions, values=PAY_METHODS, width=160, fg_color="#444444",
                                   button_color="#555555", button_hover_color="#666666")
        method.pack(side="left", padx=(0, 8))
        accent_button(actions, f"Pay ₹{f['total']:.0f}", lambda: self.pay(kind, ride, f, method.get()),
                      width=120, height=34).pack(side="left", padx=(0, 8))
        ghost_button(actions, "Cancel", lambda: self.cancel(kind, pid), color=RED, width=90, height=34).pack(side="left")

    def pay(self, kind, ride, f, method):
        pid, vehicle, name = ride[0], ride[6], ride[7]
        if not messagebox.askyesno("Confirm payment", f"Pay {name or 'driver'} by {method}?\n\n{fare_text(f)}"):
            return
        if kind == "car":
            run("INSERT INTO payment VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (self.user["id"], vehicle, f["total"], method, f["offer"], f["disc"], pid))
        else:
            run("INSERT INTO sc_payment VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (self.user["id"], vehicle, f["total"], f["offer"], f["disc"], method, pid))

        # Receipt: always saved + opened; emailed to customer and driver/owner if email is set up
        data, emails = self.receipt_data(kind, ride, f, method)
        webbrowser.open("file:///" + receipts.save_receipt(data).replace("\\", "/"))
        note = "Your receipt is open in the browser."
        if receipts.email_enabled() and any(emails):
            note += "\nEmailing a copy to you and the driver..."
            self.main.app.in_background(
                lambda: receipts.send_receipt(data, emails),
                lambda sent: messagebox.showinfo("Receipt emailed", "Receipt sent to:\n" + "\n".join(sent))
                if sent else None,
                lambda e: messagebox.showerror("Email failed", f"Couldn't email the receipt:\n{e}\n\n"
                                                               "Check email_settings.py and your internet."))
        elif not receipts.email_enabled():
            note += "\n(Email is off: fill in email_settings.py to email receipts.)"
        messagebox.showinfo("Paid", f"Payment of ₹{f['total']:.2f} successful!\n{note}")
        self.main.refresh()

    def receipt_data(self, kind, ride, f, method):
        """Everything the receipt needs, plus the customer's and driver's/owner's emails."""
        pid, _, _, pickup, dest, km, vehicle, name = ride[:8]
        customer, customer_email = run("SELECT name, email FROM customers WHERE uid=%s", (self.user["id"],), "one")
        if kind == "car":
            row = run("SELECT v.vname, d.email FROM vehicle v LEFT JOIN driver d ON d.rno = v.rno WHERE v.rno=%s",
                      (vehicle,), "one") or ("Cab", None)
            vehicle_text, provider_email, label = f"{row[0]} ({vehicle})", row[1], "Driver"
        else:
            row = run("SELECT bname, name, rno, email FROM two_wheel WHERE scid=%s", (vehicle,), "one") \
                  or ("Two", "wheeler", vehicle, None)
            vehicle_text, provider_email, label = f"{row[0]} {row[1]} ({row[2]})", row[3], "Owner"
        data = dict(pid=pid, paid_at=datetime.now().strftime("%d %b %Y, %I:%M %p"), customer=customer,
                    customer_id=self.user["id"], provider=name or "-", provider_label=label, vehicle=vehicle_text,
                    kind=kind, pickup=pickup, dest=dest, km=f"{float(km):.1f}", rate=RATE_PER_KM[kind],
                    base=f["base"], offer=f["offer"], disc=f["disc"], discount_amt=f["discount_amt"],
                    gst_amt=f["gst_amt"], total=f["total"], method=method)
        return data, [customer_email, provider_email]

    def view_receipt(self, pid):
        import os
        path = os.path.abspath(os.path.join(receipts.RECEIPT_DIR, f"receipt_{pid}.html"))
        if os.path.exists(path):
            webbrowser.open("file:///" + path.replace("\\", "/"))
        else:
            messagebox.showinfo("Receipt", "No saved receipt for this ride (it was paid before receipts existed).")

    def cancel(self, kind, pid):
        if not messagebox.askyesno("Cancel ride", f"Cancel booking {pid}?"):
            return
        table = "booked" if kind == "car" else "booked_two"
        run(f"DELETE FROM {table} WHERE pid=%s AND uid=%s", (pid, self.user["id"]))
        self.main.refresh()


class PasswordDialog(ctk.CTkToplevel):
    """Small window asking for a password (hidden with dots). .value is None if cancelled."""

    def __init__(self, app, title, message):
        super().__init__(app)
        self.value = None
        self.title(title)
        self.geometry("380x210")
        self.resizable(False, False)
        self.transient(app)
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=18)
        ctk.CTkLabel(body, text=message, justify="left", wraplength=330).pack(anchor="w")
        self.entry = ctk.CTkEntry(body, show="•", height=38, width=330, corner_radius=10)
        self.entry.pack(anchor="w", pady=12)
        self.entry.bind("<Return>", lambda e: self._ok())
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(anchor="e")
        ghost_button(row, "Cancel", self.destroy, width=90).pack(side="left", padx=6)
        ctk.CTkButton(row, text="Delete forever", width=130, height=36, corner_radius=10, fg_color=RED,
                      hover_color="#B91C1C", command=self._ok).pack(side="left")
        self.after(150, lambda: (self.grab_set(), self.entry.focus_set()))

    def _ok(self):
        self.value = self.entry.get()
        self.destroy()


class ProfilePage(ctk.CTkFrame):
    """Shared by customers and drivers."""

    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        self.main, self.user = main, main.user
        banner(self, "My profile", "Keep your details up to date.", "profile", "car")
        if self.user["role"] == "customer":
            uid, name, username, phone, email = run("SELECT uid, name, username, uphone, email FROM customers WHERE uid=%s",
                                                   (self.user["id"],), "one")
            info = f"User ID {uid}  ·  Username {username}"
        else:
            drid, name, phone, rno, email = run("SELECT drid, dname, dphone, rno, email FROM driver WHERE drid=%s",
                                                (self.user["id"],), "one")
            info = f"Driver ID {drid}  ·  Vehicle {rno}"
        ctk.CTkLabel(self, text=info, text_color=MUTED).pack(anchor="w")
        self.name = labeled_entry(self, "Name", name)
        self.phone = labeled_entry(self, "Phone", phone)
        self.email = labeled_entry(self, "Email (payment receipts are sent here)", email or "")
        self.password = labeled_entry(self, "New password (leave blank to keep)", show="•")
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(anchor="w", pady=20)
        accent_button(row, "Save changes", self.save, width=200).pack(side="left")
        ghost_button(row, "Delete my account", self.delete_account, color=RED, width=180,
                     height=40).pack(side="left", padx=16)

    def save(self):
        name, phone, pw = self.name.get().strip(), self.phone.get().strip(), self.password.get()
        email = self.email.get().strip()
        if not name or not phone:
            messagebox.showerror("Profile", "Name and phone can't be empty.")
            return
        if not valid_email(email):
            messagebox.showerror("Profile", "That email address doesn't look right.")
            return
        if self.user["role"] == "customer":
            run("UPDATE customers SET name=%s, uphone=%s, email=%s WHERE uid=%s", (name, phone, email or None, self.user["id"]))
            if pw:
                run("UPDATE customers SET passwd=%s WHERE uid=%s", (pw, self.user["id"]))
        else:
            run("UPDATE driver SET dname=%s, dphone=%s, email=%s WHERE drid=%s", (name, phone, email or None, self.user["id"]))
            run("UPDATE two_wheel SET email=%s WHERE phone=%s", (email or None, phone))  # their listed bikes too
            if pw:
                run("UPDATE driver SET passwd=%s WHERE drid=%s", (pw, self.user["id"]))
        self.user["name"] = name
        messagebox.showinfo("Profile", "Profile updated.")

    def delete_account(self):
        """Delete this customer/driver. Drivers also lose their car and listed two-wheelers.
        Paid rides and payments are KEPT as financial records (admin revenue stays correct)."""
        driver = self.user["role"] == "driver"
        what = ("your account, your car and any two-wheelers you listed.\n"
                "Ride requests waiting for you will be declined." if driver else
                "your account and any unpaid bookings.")
        if not messagebox.askyesno("Delete account", f"This permanently deletes {what}\n\n"
                                                     "Paid rides stay in the records. This can't be undone.\n\nContinue?"):
            return
        dialog = PasswordDialog(self.main.app, "Confirm deletion", "Enter your password to delete your account:")
        self.main.app.wait_window(dialog)
        if dialog.value is None:
            return
        uid = self.user["id"]
        if driver:
            ok = run("SELECT 1 FROM driver WHERE drid=%s AND passwd=%s", (uid, dialog.value), "one")
        else:
            ok = run("SELECT 1 FROM customers WHERE uid=%s AND passwd=%s", (uid, dialog.value), "one")
        if not ok:
            messagebox.showerror("Delete account", "Wrong password. Your account was NOT deleted.")
            return

        if driver:
            rno = self.user["rno"]
            phone = run("SELECT dphone FROM driver WHERE drid=%s", (uid,), "one")[0]
            bikes = [r[0] for r in run("SELECT scid FROM two_wheel WHERE phone=%s", (phone,), "all")]
            # customers waiting on this driver shouldn't wait forever
            run("UPDATE booked SET status='declined' WHERE rno=%s AND status='pending'", (rno,))
            for scid in bikes:
                run("UPDATE booked_two SET status='declined' WHERE scid=%s AND status='pending'", (scid,))
            run("DELETE FROM two_wheel WHERE phone=%s", (phone,))      # their listed two-wheelers
            run("DELETE FROM vehicle WHERE rno=%s", (rno,))            # their car
            run("DELETE FROM driver WHERE drid=%s", (uid,))            # the account
            done = f"Account deleted, along with your car and {len(bikes)} two-wheeler(s)."
        else:
            # unpaid bookings go; paid ones stay as records
            run("DELETE FROM booked WHERE uid=%s AND pid NOT IN (SELECT pid FROM payment WHERE pid IS NOT NULL)", (uid,))
            run("DELETE FROM booked_two WHERE uid=%s AND pid NOT IN (SELECT pid FROM sc_payment WHERE pid IS NOT NULL)", (uid,))
            run("DELETE FROM customers WHERE uid=%s", (uid,))
            done = "Your account has been deleted."
        messagebox.showinfo("Account deleted", done + "\n\nThanks for using Sawaari!")
        self.main.logout()


# =====================================================================
# Driver pages
# =====================================================================
class DriverDashboard(ctk.CTkFrame):
    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        self.main, self.user = main, main.user
        user = self.user
        page = ctk.CTkScrollableFrame(self, fg_color="transparent")  # whole dashboard scrolls on small screens
        page.pack(fill="both", expand=True)
        banner(page, f"Hi {user['name']}", f"Driver ID {user['id']}  ·  Vehicle {user['rno']}", "driver", "car")
        total, paid = run("SELECT COALESCE(SUM(payment), 0), COUNT(*) FROM payment WHERE rno=%s", (user["rno"],), "one")
        rides = run("""SELECT pid, date, time, pickup, dest, distance, COALESCE(status, 'accepted') FROM booked
                       WHERE rno=%s AND COALESCE(status, 'accepted') <> 'pending' ORDER BY date DESC, time DESC""",
                    (user["rno"],), "all")
        # requests waiting for this driver: their cab, plus two-wheelers they listed (matched by phone)
        phone = run("SELECT dphone FROM driver WHERE drid=%s", (user["id"],), "one")[0]
        requests = [("car",) + r for r in run(
            """SELECT b.pid, b.date, b.time, b.pickup, b.dest, b.distance, c.name, c.uphone
               FROM booked b JOIN customers c ON c.uid = b.uid
               WHERE b.rno=%s AND b.status='pending' ORDER BY b.date, b.time""", (user["rno"],), "all")]
        requests += [("bike",) + r for r in run(
            """SELECT b.pid, b.date, b.time, b.pickup, b.dest, b.distance, c.name, c.uphone
               FROM booked_two b JOIN customers c ON c.uid = b.uid JOIN two_wheel t ON t.scid = b.scid
               WHERE t.phone=%s AND b.status='pending' ORDER BY b.date, b.time""", (phone,), "all")]

        cards = ctk.CTkFrame(page, fg_color="transparent")
        cards.pack(fill="x", pady=(0, 14))
        stat_card(cards, "New requests", str(len(requests)), 0)
        stat_card(cards, "Total earned", f"₹{float(total):.0f}", 1)
        stat_card(cards, "Rides done", str(len(rides)), 2)
        stat_card(cards, "Rides paid", str(paid), 3)

        head = ctk.CTkFrame(page, fg_color="transparent")
        head.pack(fill="x", padx=(0, 8))
        ctk.CTkLabel(head, text="Ride requests", font=ctk.CTkFont(size=17, weight="bold")).pack(side="left")
        ghost_button(head, "Refresh", main.refresh, color=ACCENT, width=90, height=30).pack(side="right")
        box = ctk.CTkFrame(page, fg_color="transparent")
        box.pack(fill="x", pady=(4, 10), padx=(0, 8))
        if not requests:
            ctk.CTkLabel(box, text="No new requests right now. Press Refresh to check again.",
                         text_color=MUTED).pack(pady=14)
        for req in requests:
            self.request_card(box, req)

        ctk.CTkLabel(page, text="Your rides", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w")
        make_table(page, ["Booking ID", "Date", "Time", "Pickup", "Destination", "km", "Status"], rides, height=6)

    def request_card(self, parent, req):
        kind, pid, day, tm, pickup, dest, km, customer, cphone = req
        f = fare(km, kind)
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14, border_width=2, border_color="#3B82F6")
        card.pack(fill="x", pady=5, padx=2)
        art, colour = ("car", ACCENT) if kind == "car" else ("scooter", "#4FC3F7")
        ctk.CTkLabel(card, text="", image=vehicle_picture(art, colour, 70)).pack(side="left", padx=(12, 0), pady=8)
        info = ctk.CTkFrame(card, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, padx=14, pady=10)
        ctk.CTkLabel(info, text=f"{pickup}  →  {dest}", font=ctk.CTkFont(size=15, weight="bold"),
                     anchor="w").pack(anchor="w")
        ctk.CTkLabel(info, text=f"{float(km):.1f} km  ·  ₹{f['total']:.0f}  ·  {customer} ({cphone})  ·  "
                                f"{day} {str(tm)[:5]}  ·  ID {pid}", text_color=MUTED, anchor="w").pack(anchor="w")
        # buttons on their own row under the details, so long place names can't push them off screen
        buttons = ctk.CTkFrame(info, fg_color="transparent")
        buttons.pack(anchor="w", pady=(8, 0))
        ctk.CTkButton(buttons, text="Accept", width=110, height=36, corner_radius=10, fg_color=GREEN,
                      hover_color="#16A34A", text_color="#052E16", font=ctk.CTkFont(weight="bold"),
                      command=lambda: self.respond(kind, pid, True)).pack(side="left", padx=(0, 8))
        ghost_button(buttons, "Decline", lambda: self.respond(kind, pid, False), color=RED,
                     width=110, height=36).pack(side="left")

    def respond(self, kind, pid, accept):
        if not accept and not messagebox.askyesno("Decline ride", f"Decline booking {pid}?"):
            return
        table = "booked" if kind == "car" else "booked_two"
        run(f"UPDATE {table} SET status=%s WHERE pid=%s AND status='pending'", ("accepted" if accept else "declined", pid))
        # tell the customer by email
        if kind == "car":
            row = run("""SELECT b.pickup, b.dest, c.email, v.vname, b.rno FROM booked b
                         JOIN customers c ON c.uid = b.uid LEFT JOIN vehicle v ON v.rno = b.rno
                         WHERE b.pid=%s""", (pid,), "one")
            vehicle_text = f"{row[3]} ({row[4]})"
        else:
            row = run("""SELECT b.pickup, b.dest, c.email, t.bname, t.name, t.rno FROM booked_two b
                         JOIN customers c ON c.uid = b.uid JOIN two_wheel t ON t.scid = b.scid
                         WHERE b.pid=%s""", (pid,), "one")
            vehicle_text = f"{row[3]} {row[4]} ({row[5]})"
        driver_phone = run("SELECT dphone FROM driver WHERE drid=%s", (self.user["id"],), "one")[0]
        info = dict(pid=pid, pickup=row[0], dest=row[1], driver=self.user["name"], driver_phone=driver_phone,
                    vehicle=vehicle_text)
        if receipts.email_enabled() and row[2]:
            self.main.app.in_background(lambda: receipts.send_ride_status(info, row[2], accept), lambda sent: None,
                                        lambda e: messagebox.showerror("Email failed", f"Couldn't email the customer:\n{e}"))
        messagebox.showinfo("Ride " + ("accepted" if accept else "declined"),
                            f"Booking {pid} {'accepted. Head to the pickup point!' if accept else 'declined.'}"
                            + ("\nThe customer has been emailed." if receipts.email_enabled() and row[2] else ""))
        self.main.refresh()


class DriverVehicles(ctk.CTkFrame):
    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        self.main, self.user = main, main.user
        banner(self, "My vehicles", "Your car details and two-wheelers you rent out.", "vehicles", "bike")
        cols = ctk.CTkFrame(self, fg_color="transparent")
        cols.pack(fill="both", expand=True)

        car_box = ctk.CTkFrame(cols, fg_color=CARD, corner_radius=14)
        car_box.pack(side="left", fill="both", expand=True, padx=(0, 10))
        inner = ctk.CTkFrame(car_box, fg_color="transparent")
        inner.pack(fill="both", padx=20, pady=16)
        self.car = run("SELECT vname, color, ac FROM vehicle WHERE rno=%s", (self.user["rno"],), "one")
        ctk.CTkLabel(inner, text=f"Car  ·  {self.user['rno']}", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w")
        car_colour = assets.colour_for(self.car[1]) if self.car else "#6B7280"
        ctk.CTkLabel(inner, text="", image=vehicle_picture("car", car_colour, 220)).pack(anchor="w", pady=(6, 0))
        self.vname = labeled_entry(inner, "Car model", self.car[0] if self.car else "")
        self.color = labeled_entry(inner, "Colour (max 6 letters)", self.car[1] if self.car else "")
        ctk.CTkLabel(inner, text="Air conditioning", text_color=MUTED).pack(anchor="w", pady=(8, 2))
        self.ac = ctk.CTkSegmentedButton(inner, values=["AC", "NON-AC"], **SEGMENT)
        self.ac.set("NON-AC" if self.car and self.car[2].upper() != "AC" else "AC")
        self.ac.pack(anchor="w")
        accent_button(inner, "Save car", self.save_car, width=200).pack(anchor="w", pady=18)

        bike_box = ctk.CTkFrame(cols, fg_color=CARD, corner_radius=14)
        bike_box.pack(side="left", fill="both", expand=True, padx=(10, 0))
        inner = ctk.CTkFrame(bike_box, fg_color="transparent")
        inner.pack(fill="both", padx=20, pady=16)
        ctk.CTkLabel(inner, text="List a two-wheeler for rent", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w")
        self.brand = labeled_entry(inner, "Brand")
        self.model = labeled_entry(inner, "Model (max 10 letters)")
        self.bike_reg = labeled_entry(inner, "Registration no.")
        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(anchor="w", pady=(10, 0))
        self.btype = ctk.CTkOptionMenu(row, values=["scooter", "bike"], width=150, fg_color="#333333",
                                       button_color="#444444")
        self.btype.pack(side="left", padx=(0, 10))
        self.fuel = ctk.CTkOptionMenu(row, values=["petrol", "electric"], width=150, fg_color="#333333",
                                      button_color="#444444")
        self.fuel.pack(side="left")
        accent_button(inner, "Add two-wheeler", self.add_bike, width=200).pack(anchor="w", pady=18)

    def save_car(self):
        vname, color, ac = self.vname.get().strip(), self.color.get().strip(), self.ac.get()
        if not vname or len(vname) > 30 or len(color) > 6:
            messagebox.showerror("Car", "Enter a model (max 30 letters) and a colour (max 6 letters).")
            return
        if self.car:
            run("UPDATE vehicle SET vname=%s, color=%s, ac=%s WHERE rno=%s", (vname, color, ac, self.user["rno"]))
        else:
            run("INSERT INTO vehicle VALUES (%s,%s,%s,%s)", (self.user["rno"], color or "white", ac, vname))
        messagebox.showinfo("Car", "Car saved. Customers can book you now!")
        self.main.refresh()

    def add_bike(self):
        brand, model, reg = self.brand.get().strip(), self.model.get().strip(), self.bike_reg.get().strip().upper()
        if not all([brand, model, reg]) or len(model) > 10 or len(brand) > 30:
            messagebox.showerror("Two-wheeler", "Fill brand, model (max 10 letters) and registration number.")
            return
        if run("SELECT 1 FROM two_wheel WHERE rno=%s", (reg,), "one"):
            messagebox.showerror("Two-wheeler", "That registration number is already listed.")
            return
        phone, email = run("SELECT dphone, email FROM driver WHERE rno=%s", (self.user["rno"],), "one")
        scid = new_id("two_wheel", "scid", lambda: str(random.randint(3000, 9999)))
        run("INSERT INTO two_wheel (scid, bname, type, ftype, name, rno, phone, o_name, email) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (scid, brand, self.btype.get(), self.fuel.get(), model, reg, phone, self.user["name"], email))
        messagebox.showinfo("Two-wheeler", f"Listed! Vehicle id {scid}.")
        self.main.refresh()


# =====================================================================
# Admin pages
# =====================================================================
class AdminOverview(ctk.CTkFrame):
    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        banner(self, "Admin dashboard", "Everything happening on Sawaari.", "admin", "car")
        count = lambda sql: run(sql, fetch="one")[0]
        rides = count("SELECT COUNT(*) FROM booked") + count("SELECT COUNT(*) FROM booked_two")
        revenue = float(count("SELECT COALESCE(SUM(payment),0) FROM payment")) + \
                  float(count("SELECT COALESCE(SUM(payment),0) FROM sc_payment"))
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", pady=(0, 20))
        stat_card(cards, "Customers", str(count("SELECT COUNT(*) FROM customers")), 0)
        stat_card(cards, "Drivers", str(count("SELECT COUNT(*) FROM driver")), 1)
        stat_card(cards, "Rides", str(rides), 2)
        stat_card(cards, "Revenue", f"₹{revenue:.0f}", 3)

        box = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        box.pack(fill="both", expand=True)
        ctk.CTkLabel(box, text="Popular destinations", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w", padx=20, pady=(16, 8))
        top = run("""SELECT dest, COUNT(*) AS n FROM
                     (SELECT dest FROM booked UNION ALL SELECT dest FROM booked_two) AS all_rides
                     GROUP BY dest ORDER BY n DESC LIMIT 8""", fetch="all")
        if not top:
            ctk.CTkLabel(box, text="No rides yet.", text_color=MUTED).pack(anchor="w", padx=20)
        biggest = max((n for _, n in top), default=1)
        for i, (dest, n) in enumerate(top):  # simple bar chart from progress bars
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=4)
            ctk.CTkLabel(row, text=dest[:40], width=300, anchor="w").pack(side="left")
            bar = ctk.CTkProgressBar(row, progress_color=STAT_COLOURS[i % len(STAT_COLOURS)], height=16)
            bar.set(n / biggest)
            bar.pack(side="left", fill="x", expand=True, padx=10)
            ctk.CTkLabel(row, text=str(n), width=30).pack(side="left")


class AdminFleet(ctk.CTkFrame):
    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        self.main = main
        banner(self, "Fleet", "All cabs and two-wheelers on Sawaari (view only).", "fleet", "car")
        cars = run("""SELECT v.rno, v.vname, v.color, v.ac, d.dname, d.dphone
                      FROM vehicle v LEFT JOIN driver d ON d.rno = v.rno""", fetch="all")
        bikes = run("SELECT scid, bname, name, type, ftype, rno, o_name, phone FROM two_wheel", fetch="all")
        ctk.CTkLabel(self, text="Cabs", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w")
        self.car_table = make_table(self, ["Reg no", "Model", "Colour", "AC", "Driver", "Phone"], cars, height=6)
        ctk.CTkLabel(self, text="Two-wheelers", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w", pady=(16, 0))
        self.bike_table = make_table(self, ["ID", "Brand", "Model", "Type", "Fuel", "Reg no", "Owner", "Phone"], bikes, height=6)
        ctk.CTkLabel(self, text="Vehicles are removed automatically when their driver deletes their account.",
                     text_color=MUTED).pack(anchor="w")


class AdminBookings(ctk.CTkFrame):
    SECTIONS = [
        ("Cab bookings", "SELECT uid, rno, date, time, pickup, dest, distance, pid, COALESCE(status, 'accepted') "
                         "FROM booked ORDER BY date DESC, time DESC",
         ["User", "Reg no", "Date", "Time", "Pickup", "Destination", "km", "Booking ID", "Status"]),
        ("Bike bookings", "SELECT uid, scid, date, time, pickup, dest, distance, pid, COALESCE(status, 'accepted') "
                          "FROM booked_two ORDER BY date DESC, time DESC",
         ["User", "Vehicle", "Date", "Time", "Pickup", "Destination", "km", "Booking ID", "Status"]),
        ("Cab payments", "SELECT uid, rno, payment, payment_type, offer, discount, pid FROM payment",
         ["User", "Reg no", "Amount", "Method", "Offer", "Discount", "Booking ID"]),
        ("Bike payments", "SELECT uid, scid, payment, ptype, offer, disc, pid FROM sc_payment",
         ["User", "Vehicle", "Amount", "Method", "Offer", "Discount", "Booking ID"]),
    ]

    def __init__(self, parent, main):
        super().__init__(parent, fg_color="transparent")
        banner(self, "Bookings & payments", "Full history. Export any table to CSV (opens in Excel).", "bookings", "scooter")
        tabs = ctk.CTkTabview(self, **TABS)
        tabs.pack(fill="both", expand=True)
        for title, sql, columns in self.SECTIONS:
            rows = run(sql, fetch="all")
            tab = tabs.add(f"{title} ({len(rows)})")
            make_table(tab, columns, rows, height=14)
            ghost_button(tab, "Export CSV", lambda t=title, c=columns, r=rows: self.export(t, c, r),
                         color=ACCENT, width=140).pack(anchor="w")

    @staticmethod
    def export(title, columns, rows):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=f"{title.replace(' ', '_')}.csv",
                                            filetypes=[("CSV files", "*.csv")])
        if path:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(columns)
                writer.writerows([[str(v) for v in row] for row in rows])
            messagebox.showinfo("Export", f"Saved to {path}")


# =====================================================================
if __name__ == "__main__":
    try:
        run("SELECT 1 FROM customers LIMIT 1", fetch="all")
    except Exception as e:  # noqa: BLE001
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("Sawaari", f"Can't connect to the MySQL database:\n{e}\n\n"
                                        "Check MySQL is running, your password in db_settings.py, "
                                        "and that you ran setup_database.sql.")
        raise SystemExit(1)
    ensure_email_columns()
    App().mainloop()
