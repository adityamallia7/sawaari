<p align="center">
  <img src="docs/logo.png" width="96" alt="Sawaari logo">
</p>

<h1 align="center">Sawaari</h1>
<p align="center"><b>Cab and bike booking desktop app with live maps, built in Python and MySQL</b></p>

<p align="center">
  <img src="docs/screenshots/booking.png" width="85%" alt="Booking page with live map">
</p>

Sawaari lets customers book cabs and two-wheelers between **any two places**. It finds the places on
OpenStreetMap, gets the real road route and distance, and shows it on a map inside the app. Drivers get the
ride request by email and accept or decline it in the app; after the trip the customer pays and both get a
PDF receipt by email.

It started as my Class 12 project, a console program where every ride began at Kochi airport and could go
to only ten hard-coded places (the original code is in [`legacy/`](legacy/)). I rebuilt it with a full
graphical interface, live maps and notifications.

## Features

- **Any pickup, any destination**: place search on OpenStreetMap, real road distance and travel time, and the route drawn on a live map
- **Cabs and two-wheelers**: Rs 10/km for cabs and Rs 6/km for bikes, plus festival discounts by month and 5% GST
- **Ride requests**: the driver is emailed the trip details and accepts or declines in the app, and the customer is emailed the result
- **Rebook in one click** after a decline, with the same trip filled in
- **Payments and receipts**: UPI, cash, card or net banking, with a receipt on screen and a PDF copy emailed to the customer and the driver
- **Three roles**: customer, driver and admin, each with their own dashboard
- **Account deletion**: password-confirmed. A driver's vehicles are removed with their account; paid rides stay in the records.
- **No image files**: all the car, scooter and bike illustrations are drawn in code with Pillow

## Screenshots

| Login | My rides |
|---|---|
| ![Login](docs/screenshots/login.png) | ![My rides](docs/screenshots/my_rides.png) |
| **Driver dashboard** | **Admin dashboard** |
| ![Driver dashboard](docs/screenshots/driver_dashboard.png) | ![Admin dashboard](docs/screenshots/admin_overview.png) |
| **Receipt** | **Receipt email with PDF** |
| ![Receipt](docs/screenshots/receipt.png) | ![Receipt email](docs/screenshots/receipt_email.png) |

More screenshots are in [`docs/screenshots/`](docs/screenshots/).

## Tech stack

| Technology | Used for |
|---|---|
| Python 3.12 | The whole app |
| CustomTkinter | The window and all the screens |
| TkinterMapView | The map and route inside the app |
| MySQL 8.4 + mysql-connector-python | Customers, drivers, vehicles, bookings and payments |
| OpenStreetMap Nominatim | Finding places from what the user types |
| OSRM | Road route, distance and travel time |
| Esri map tiles | Street map and satellite images |
| Pillow | Vehicle illustrations, logo and banners |
| ReportLab | PDF receipts |
| Gmail SMTP | Ride requests, ride updates and receipts by email |

## Setup (Windows)

1. **Install** [Python 3.12](https://www.python.org/downloads/) (tick *Add Python to PATH*) and
   [MySQL 8.4](https://dev.mysql.com/downloads/mysql/).
2. **Create the database.** In the *MySQL Command Line Client*, run:
   ```
   source C:/path/to/sawaari/setup_database.sql
   ```
3. **Install the Python packages** in the project folder:
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **Add your MySQL password.** Copy `db_settings.example.py` to `db_settings.py` and put your MySQL root password in it.
5. **Optional, to turn on email:** copy `email_settings.example.py` to `email_settings.py` and add a Gmail address
   with an [App Password](https://myaccount.google.com/apppasswords).
6. **Run the app:**
   ```
   python gui.py
   ```

The first run adds a few new columns (email, ride status) to the database automatically.

### Demo logins (from `setup_database.sql`)

| Role | Username | Password |
|---|---|---|
| Customer | `aditya` | `pass123` |
| Driver | `KL07AB1234` | `drive123` |
| Admin | `admin` | `cbsym2025` |

## Project structure

```
gui.py                     main desktop app (all screens)
maps_helper.py             place search (Nominatim), routes (OSRM), browser map (Folium)
receipts.py                HTML/PDF receipts and all emails
assets.py                  draws the vehicles, logo and banners with Pillow
setup_database.sql         creates the cab_management database with sample data
sawaari.py                 console version (the Class 12 program updated with live maps)
legacy/                    my original Class 12 code
db_settings.example.py     template for your MySQL password (copy to db_settings.py)
email_settings.example.py  template for Gmail settings (copy to email_settings.py)
```

## Running tests

Install the development dependencies and run the automated suite from the project folder:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The map-service tests mock HTTP responses, so they do not call OpenStreetMap or OSRM. GitHub Actions runs the same suite on pushes to `main` and on pull requests.

## Notes

- The free OpenStreetMap and OSRM servers allow about one request per second, which is fine for a demo but not for real traffic.
- Passwords are stored as plain text in the database. Hashing them (e.g. with bcrypt) is the next improvement.
- This is a student project, not a production service.

## License

Released under the [MIT License](LICENSE): free to use, copy and modify, as long as the license notice is kept.

## Credits

The core idea and the first version of this project were mine, from my Class 12 project. I knew the code needed
a lot of updating, so I rebuilt it with help from **Claude**, an AI coding assistant, for writing and debugging
the new code. I decided the features and set up and tested everything on my own laptop.

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors · Routing by
[OSRM](https://project-osrm.org/) · Map tiles © Esri.
