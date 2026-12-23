#Importing all reqd modules
import mysql.connector as ms
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
import random as r
from tabulate import tabulate
from datetime import datetime as dt
from datetime import date
import time
from maps_helper import plan_trip  # NEW: live maps (OpenStreetMap + OSRM + Folium)

#establishing connection between mysql and python
try:  # your MySQL password lives in db_settings.py, which is NOT uploaded to GitHub
    from db_settings import DB_PASSWORD
except ImportError:
    DB_PASSWORD = ''  # copy db_settings.example.py to db_settings.py and put your password there
cn=ms.connect(host='localhost',user='root',passwd=DB_PASSWORD,database='cab_management')
cur=cn.cursor()

#function definition for login page
def entry():
    global users
    global userids
    root = tk.Tk()
    # Function for login
    def login(event=None):  # Allow event to be None for key binding
        username,password = entry_username.get(), entry_password.get()
        if username in users and users[username]==password:
            if username in userids:
                uid = userids[username]
                messagebox.showinfo("Login", f"Login successful! Welcome, {username}. Your userid is {uid}")
            else:
                messagebox.showinfo("Login", f"Login successful! Welcome, {username}")
            root.destroy()  # Close the login window after successful login
        else:
            messagebox.showerror("Login", "Invalid username or password.")

    # Function to open signup screen
    def open_signup():
        signup_screen = tk.Toplevel(root)
        signup_screen.attributes("-fullscreen", True)

        def handle_signup():
            global code
            name, username, password, phone = signup_name.get(), signup_username.get(), signup_password.get(), signup_phone.get()
            uid = str(uids.pop())  # FIX: take a new random id each signup (old code reused the same one)
            if all([name, username, password, phone]):
                if username in users:
                    messagebox.showerror("Signup", "Username already exists!")
                else:
                    users[username] = password
                    if code == 'c':#checking code whether its c and inserting signed up account's details into customers table
                        cur.execute("INSERT INTO customers (uid,name,username,passwd,uphone) VALUES (%s,%s,%s,%s,%s)", (uid, name, username, password, phone))
                        cn.commit()
                    elif code == 'd':#checking code whether its d and inserting signed up account's details into driver table
                        cur.execute("INSERT INTO driver (drid,dname,dphone,rno,passwd) VALUES (%s,%s,%s,%s,%s)", (uid, name, phone, username, password))
                        cn.commit()
                    messagebox.showinfo("Signup", f"Signup successful! Welcome, {name}! Your userid is {uid}")
                    signup_screen.destroy()
            else:
                messagebox.showerror("Signup", "Please fill in all fields.")

        for i, (text, var) in enumerate([("Full Name:", None), ("Create Username (or registration no):", None), ("Create Password:", "*"), ("Phone Number:", None)]):
            tk.Label(signup_screen, text=text, font=("Helvetica", 16), bg='#000000', fg='white').pack(pady=10)
            e = tk.Entry(signup_screen, font=("Helvetica", 16), show=var if var else "")
            e.pack()
            if i == 0:
                signup_name = e
            elif i == 1:
                signup_username = e
            elif i == 2:
                signup_password = e
            else:
                signup_phone = e
        tk.Button(signup_screen, text="Signup", font=("Helvetica", 16), command=handle_signup).pack(pady=20)

    # Setup root window
    root.attributes("-fullscreen", True)
    root.bind("<Escape>", lambda event: root.attributes("-fullscreen", False))
    root.title('SAWAARI - Cab & Bike Booking')
    
    canvas = tk.Canvas(root, width=root.winfo_screenwidth(), height=root.winfo_screenheight(), bg='#111111')
    canvas.pack(fill="both", expand=True)
    try:  # FIX: background image is optional now; app still works if car.jpg is missing
        image = Image.open("car.jpg").resize((root.winfo_screenwidth(), root.winfo_screenheight()))
        bg_image = ImageTk.PhotoImage(image)
        canvas.create_image(0, 0, image=bg_image, anchor="nw")
        canvas.bg_image = bg_image  # keep a reference so Tkinter doesn't delete the picture
    except FileNotFoundError:
        pass
    canvas.create_window(root.winfo_screenwidth() // 2, 100, window=tk.Label(root, text="Welcome Back!", font=("Helvetica", 28), bg='#000000', fg='white'))

    # Username and password fields
    for i, (text, var) in enumerate([("Username:", None), ("Password:", "*")]):
        canvas.create_window(root.winfo_screenwidth() // 3, 200 + i * 50, window=tk.Label(root, text=text, font=("Helvetica", 16), bg='#000000', fg='white'))
        e = tk.Entry(root, font=("Helvetica", 16), show=var if var else "")
        canvas.create_window(root.winfo_screenwidth() // 1.5, 200 + i * 50, window=e)
        if i == 0:
            entry_username = e
            entry_username.focus_set()  # Set focus on username entry
        else:
            entry_password = e

    # Bind Enter key to login function
    root.bind("<Return>", login)

    # Login and Signup buttons
    canvas.create_window(root.winfo_screenwidth() // 2, 350, window=tk.Button(root, text="Login", font=("Helvetica", 16), command=login))
    canvas.create_window(root.winfo_screenwidth() // 2, 400, window=tk.Button(root, text="Signup", font=("Helvetica", 16), command=open_signup))

    footer_label = tk.Label(root, text="SAWAARI - Cab & Bike Booking with Live Maps\n©2026", font=("Helvetica", 10), bg='#000000', fg='white')
    canvas.create_window(root.winfo_screenwidth() // 2, 500, window=footer_label)

    root.mainloop()

code = input('Type c for customer, a for admin, and d for driver: ').lower()
# Dictionary to store username and password
users = {'admin': 'cbsym2025'}
userids = {}#dictionary to store user ids (customers and drivers)

try:
    if code=='c':#loading the customers usernames and passwords from database table customer for that checking whether the code is c
        cur.execute('select uid,name,username,passwd,uphone from customers')
        recs=cur.fetchall()
        for i in range(len(recs)):
            user=recs[i][2]
            pwd=recs[i][3]
            users[user]=pwd
            userids[user]=recs[i][0]
    elif code=='d':#checking whether code is d so that the usernames and passwds of drivers can be loaded databse table drivers 
        cur.execute('select drid,dname,dphone,rno,passwd from driver')  # FIX: named columns (table may have an email column now)
        recs=cur.fetchall()
        for i in range(len(recs)):
            drv=recs[i][3]
            pwd=recs[i][-1]
            users[drv]=pwd
            userids[drv]=recs[i][0]
except:
    print('table is empty')

uids=r.sample(range(1,1001),1000)#creating a list of random number from 1,1000
ind=r.sample(range(1000),1000)#creating a list of random 1000 numbers so as to use it as an index
'''if code in 'acd':#opening login page only if code is valid
    entry()'''

admin='cbsym2025'#admin's passwd
ans=''
print()
while ans=='':
    if code=='a':
        entry()
        print('\t\t\t\t*Welcome Admin*')
        passwd=input('enter password once more to confirm: ')
        ans=''
        if passwd==admin:#confirming passwd
            while ans=='':
                print('*'*90)
                print('\t\t\t\t*Menu of Admin*')
                print('\t\t\t\ta)update car')
                print('\t\t\t\tb)remove vehicle')
                print('\t\t\t\tc)display car')
                print('\t\t\t\td)display two_wheelers')
                print('\t\t\t\te)Display booked rides history')
                print('\t\t\t\tf)to exit')
                ch=input('enter choice:a/b/c/d/e/f: ').lower()
                if ch=='a':
                    print('THESE ARE THE AVAILABLE ATTRIBUTES: ')
                    print()
                    print("[RNO(CAN'T BE UPDATED),COLOR,AC,VNAME]")
                    uopt=input('enter attribute name to updated :').lower()
                    if uopt=='rno':
                        print("Sorry this can't be updated by you")
                    else:
                        try:
                            rno=input('enter registration no: ')
                            urec=input('enter updated value: ')
                            query="update vehicle set "+uopt+"='{}' where rno='{}'"
                            cur.execute(query.format(urec,rno))
                            cn.commit()
                            print('rows affected: ',cur.rowcount)
                        except:
                            print('INVALID ATTRIBUTE')
                elif ch=='b':
                    rno=input('enter registration no: ')
                    query='delete from vehicle where rno={}'
                    cur.execute(f"delete from vehicle where rno='{rno}'")
                    cn.commit()
                    print('rows affected: ',cur.rowcount)
                    
                elif ch=='c':
                    cur.execute('select * from vehicle')
                    recs=cur.fetchall()
                    length=len(recs)
                    if length>=1:
                        print(tabulate(recs,headers=['rno','color','ac','vname'],tablefmt='grid'))
                    else:
                        print('table is empty')
                    
                elif ch=='d':
                    cur.execute('select * from two_wheel')
                    recs=cur.fetchall()
                    length=len(recs)
                    if length>=1:
                        print(tabulate(recs,headers=['scid','Company','type','fuel','name','rno','phone','o_name'],tablefmt='grid'))
                    else:
                        print('table is empty')
                elif ch=='e':
                    print('*'*90)
                    print('1.Car booking history')
                    print('2.Two Wheeler Booking History')
                    print()
                    opt=input('enter 1/2: ')
                    if opt=='1':
                        cur.execute('select uid,rno,time,date,dest,pickup,pid,distance from booked')
                        recs=cur.fetchall()
                        print(tabulate(recs,headers=['uid','rno','time','date','dest','pickup','pid','distance'],tablefmt='grid'))
                        cn.commit()
                    elif opt=='2':
                        cur.execute('select uid,scid,time,date,dest,pickup,pid,distance from booked_two')
                        recs=cur.fetchall()
                        print(tabulate(recs,headers=['uid','scid','time','date','dest','pickup','pid','distance'],tablefmt='grid'))
                        cn.commit()
                    else:
                        print('Invalid choice try again!! 1/2')
                elif ch=='f':
                    break
                else:
                    print('*INVALID CHOICE*,try again a/b/c/d/e')
                print('press enter key to continue: ')
                ans=input()
        else:
            print('INCORRECT PASSWORD!!!TRY AGAIN')
    #Admin's menu ends here
    elif code=='c':
        ans=''
        entry()
        while ans=='':
            print("\t\t\t\t+-----------------------------------------------+")
            print("\t\t\t\t|              WELCOME TO SAWAARI               |")
            print("\t\t\t\t|                                               |")
            print("\t\t\t\t|              CUSTOMER                         |")
            print("\t\t\t\t+-----------------------------------------------+")
            print('\t\t\t\tWhat do you want to do?')
            print('\t\t\t\t1.Update customer details')
            print('\t\t\t\t2.Book a car')
            print('\t\t\t\t3.Rent a two wheeler')
            print('\t\t\t\t4.Cancel Booking')
            print('\t\t\t\t5.Make a payment')
            print('*'*90)
            opt=input('enter your choice: ')
            if opt=='1':
                user=int(input('enter your user id :'))
                cur.execute('select uid,name,username,passwd,uphone from customers where uid=%s', (user,))
                rec=cur.fetchall()
                print(tabulate(rec,headers=['uid','name','username','passwd','uphone'],tablefmt='grid'))#displaying customer's details
                att=input('enter attribute to be updated: ').lower()#attribute to be updated is entered
                if att=='uid':
                    print("You can't change your predefined userid")
                else:
                    if att in ['name','passwd','username','uphone']:
                        n_val=input('enter new value: ')
                        q='update customers set '+att+"='{}' where uid='{}'"#updation process
                        cur.execute(q.format(n_val,user))
                        print('rows affected: ',cur.rowcount)#printing number of rows affected
                        cn.commit()
                    else:
                        print('Invalid Attribute name,Try again')
            elif opt=='2':#booking a car
                up=10;f=1
                print('Booking a cab.....')
                print()
                uid=input('enter user id: ')
                print()
                # NEW: real pickup & destination from OpenStreetMap (replaces the old fixed Airport menu)
                pick, dest, dist = plan_trip()
                print()
                if f!=0:#f=0 if invalid choice is entered so checking if given destination is valid or not
                    pids=r.sample(range(1,1001),1000)#creating a list of random number from 1,1000
                    ind=r.sample(range(1000),1000)#creating a list of random 1000 numbers so as to use it as an index
                    i=ind[0]
                    pid='P'+str(pids[i])
                    payment=dist*up
                    print('select a name from this list of drivers: ')
                    cur.execute('select dname,dphone,driver.rno,AC from driver,vehicle where driver.rno=vehicle.rno')
                    recs=cur.fetchall()
                    cn.commit()
                    print(tabulate(recs,headers=['dname','dphone','rno','AC/NON-AC'],tablefmt='grid'))
                    rno=input('enter registration number of the cab you want to book: ').strip().upper()
                    cur.execute("select dname,dphone from driver where rno=%s", (rno,))
                    recs=cur.fetchone()
                    while recs is None:  # FIX: re-ask instead of crashing on a wrong reg no
                        rno=input('No cab with that number. Enter a registration number from the list: ').strip().upper()
                        cur.execute("select dname,dphone from driver where rno=%s", (rno,))
                        recs=cur.fetchone()
                    print('Please make a call to this number to book the cab: ',recs[1])
                    print()
                    print("driver's name is: ",recs[0])
                    print()
                    print('Booked Successfully!!')
                    print(f'Trip: {pick} -> {dest} ({dist} km), estimated fare Rs {payment:.0f} before offers/GST')
                    now = dt.now()
                    ct=now.strftime("%H:%M:%S")
                    tdt=date.today()
                    cur.execute("insert into booked (uid,rno,time,date,dest,pickup,pid,distance) values(%s,%s,%s,%s,%s,%s,%s,%s)", (uid, rno, ct, tdt, dest, pick, pid, dist))
                    cn.commit()
                else:
                    print('Select Your destination correctly')
            elif opt=='3':
                #booking of two_wheeler also follows the same procedure as that of cars
                print('Booking a two wheeler: ')
                uid=input('enter user id: ')
                print()
                # NEW: real pickup & destination from OpenStreetMap (replaces the old fixed Airport menu)
                f=1;up=10
                pick, dest, dist = plan_trip()
                print()
                if f!=0:#f=0 for invalid choice so checking if choice entered is valid
                    pids=r.sample(range(1,1001),1000)#creating a list of random number from 1,1000
                    ind=r.sample(range(1000),1000)#creating a list of random 1000 numbers so as to use it as an index
                    i=ind[0]
                    pid='P'+str(pids[i])
                    payment=dist*up
                    print('select a two wheeler for the list below: ')
                    cur.execute('select * from two_wheel')
                    recs=cur.fetchall()
                    cn.commit()
                    print(tabulate(recs,headers=['scid','brand','type','fuel','name','reg no','phone','owner'],tablefmt='grid'))
                    scid=input('enter scid: ').strip()
                    cur.execute("select o_name,phone from two_wheel where scid=%s", (scid,))
                    rec=cur.fetchone()
                    while rec is None:  # FIX: re-ask instead of crashing on a wrong id
                        scid=input('No two wheeler with that id. Enter a scid from the list: ').strip()
                        cur.execute("select o_name,phone from two_wheel where scid=%s", (scid,))
                        rec=cur.fetchone()
                    cn.commit()
                    print()
                    print('Please contact the owner on this number to rent your two_wheeler: ',rec[1])
                    print()
                    print("owner's name: ",rec[0])
                    print()
                    print('Booked Successfully')
                    print(f'Trip: {pick} -> {dest} ({dist} km), estimated fare Rs {payment:.0f} before offers/GST')
                    now = dt.now()
                    ct=now.strftime("%H:%M:%S")
                    tdt=date.today()
                    cur.execute("insert into booked_two (uid,scid,time,date,dest,pickup,pid,distance) values(%s,%s,%s,%s,%s,%s,%s,%s)", (uid, scid, ct, tdt, dest, pick, pid, dist))
                    cn.commit()
                else:
                    print('Select Your destination correctly')
            elif opt=='4':#cancelling rides here
                uid=input('enter user id: ')
                print('Which one did u book? ')#asking user which type of vehicle he booked
                print('1.Two wheeler')
                print('2.Car')
                ch=input('enter your choice: ')
                if ch=='1':#for 1 booked_two table is accessed and appropriate data is displayed 
                    cur.execute("select uid,scid,pickup,dest,pid from booked_two where uid=%s", (uid,))
                    recs=cur.fetchall()
                    print(tabulate(recs,headers=['uid','scid','pickup','destination','pid'],tablefmt='grid'))
                    pid=input('enter pid of you want to cancel: ')
                    inp=input('Are you sure you want to cancel this ride?(Y/N): ')
                    if inp in 'yY':
                        cur.execute("delete from booked_two where pid=%s", (pid,))
                        cn.commit()  # FIX: without commit the cancellation was never saved
                        rows=cur.rowcount  # FIX: was 'r', which overwrote the random module
                        if rows==0:
                            print('Invalid pid entered')
                        else:
                            print('cancelled successfully')
                    else:
                        print('You cancelled this request')
                elif ch=='2':#for 2 booked table is accessed which contains information abt cars booked 
                    cur.execute("select uid,rno,pickup,dest,pid from booked where uid=%s", (uid,))
                    recs=cur.fetchall()  # FIX: results were never read -> 'Unread result found' error
                    print(tabulate(recs,headers=['uid','regno','pickup','destination','pid'],tablefmt='grid'))
                    pid=input('enter pid of booking you want to cancel: ')
                    inp=input('Are you sure you want to cancel this ride?(Y/N): ')
                    if inp in 'yY':
                        cur.execute("delete from booked where pid=%s", (pid,))
                        cn.commit()  # FIX: without commit the cancellation was never saved
                        rows=cur.rowcount  # FIX: was 'r', which overwrote the random module
                        if rows==0:
                            print('invalid pid entered')
                        else:
                            print('cancelled successfully')
                    else:
                        print('You cancelled this request')
                
            elif opt=='5':
                up=10#unit price 
                print('*'*90)
                print('\t\t\t\tPayment Portal: ')
                print('\t\t\t\tenter Mode of payment: ')
                print('\t\t\t\tNet Banking')
                print('\t\t\t\tUPI')
                print('\t\t\t\tCash')
                print('\t\t\t\tdebit/credit card')
                print('*'*90)
                now = dt.now()
                ct=now.strftime("%H:%M:%S")
                tdt=date.today()
                ch=input('enter your choice: ')
                cd=input('enter code s for scooter and c for car: ').lower()#asking user which payment he wants to make
                uid=input('enter your user id: ')
                cur.execute(f"select name from customers where uid='{uid}'")
                name=(cur.fetchone())[0]
                cm=dt.now().month#the month attribute of now() returns the month in numericals
                
                #offer is provided based on the current calculated month 
                if cm==1:
                    off='new year'
                    disc=0.25
                elif cm==4:
                    off='vishu'
                    disc=0.25
                elif cm==7 or cm==8:
                    off='onam'
                    disc=0.5
                elif cm==10 or cm==11:
                    off='navrathri'
                    disc=0.15
                elif cm==12:
                    off='christmas'
                    disc=0.5
                else:
                    off='Null'
                    disc=0
                if cd=='c':
                    cur.execute("select rno,pickup,dest,pid,distance from booked where uid=%s", (uid,))
                    recs=cur.fetchall()
                    print(tabulate(recs,['Regno','pickup','destination','pid','distance'],tablefmt='grid'))
                    print()
                    print('*The bottom most one is the most recent one make the payment accordingly*')
                    print()
                    pid=input('enter pid of the ride for which the payment has to be made: ')
                    cur.execute(f"select payment from payment where pid='{pid}'")
                    recs=cur.fetchall()
                    if len(recs)==1:
                        print('Payment already made for this payment id')
                    else:
                        rno=input('enter registration number of vehicle: ')
                        cur.execute(f"select dname from driver where rno='{rno}'")
                        dname=(cur.fetchone())[0]
                        cur.execute(f"select distance from booked where pid='{pid}'")
                        rec=cur.fetchone()
                        dist=rec[0]
                        print(dist)
                        payment=dist*up
                        l=[[uid,name,payment,dname,rno]]
                        payment=payment-(payment*disc)
                        payment=payment+(payment*0.05)#GST
                        print('*'*90)
                        print('\t\t\t\tBILL')
                        print(tabulate(l,headers=['userid','name','Amount',"Driver's name",'regno'],tablefmt='fancy_grid'))
                        print('_'*90)
                        print()
                        print('GST= 5%'.center(40))
                        print('Offer this month: ',off)
                        print('Your discount: ',disc*100,'%')
                        print('Net Amt: ',payment)
                        print('\t\t',ct,'\t\t',tdt)
                        print('*'*90)
                        cf=input('Press Y to confirm payment: ')
                        if cf in 'yY':
                            cur.execute(f"insert into payment values('{uid}','{rno}',{payment},'{ch}','{off}',{disc},'{pid}')")
                            cn.commit()
                            print()
                            print(f'payment was made by {name} to {dname}')
                            print()
                        else:
                            print('Payment wasnt made.... ')
                            print()
                elif cd=='s':
                    cur.execute("select scid,pickup,dest,pid,distance from booked_two where uid=%s", (uid,))
                    recs=cur.fetchall()
                    print(tabulate(recs,['Scid','pickup','destination','pid','distance'],tablefmt='grid'))
                    pid=input('enter pid of the ride for which the payment has to be made: ')
                    cur.execute(f"select payment from sc_payment where pid='{pid}'")
                    recs=cur.fetchall()
                    if len(recs)==1:
                        print('Payment already made for this payment id')
                    else:
                        scid=input('enter vehicle id: ')
                        cur.execute("select o_name,rno from two_wheel where scid=%s", (scid,))
                        oname,rno=cur.fetchone()  # FIX: rno was undefined here before
                        cur.execute(f"select distance from booked_two where pid='{pid}'")
                        rec=cur.fetchone()
                        dist=rec[0]
                        payment=dist*up
                        l=[[uid,name,payment,oname,rno]]
                        payment=payment-(payment*disc)
                        payment=payment+(payment*0.05)#GST
                        print('*'*90)
                        print('\t\t\t\tBILL')
                        print(tabulate(l,headers=['userid','name','Amount','vehicle owner','regno'],tablefmt='fancy_grid'))
                        print('_'*90)
                        print()
                        print('GST= 5%'.center(40))
                        print('Offer this month: ',off)
                        print('Your discount: ',disc*100,'%')
                        print('Net Amt: ',payment)
                        print('\t\t',ct,'\t\t',tdt)
                        print('*'*90)
                        cf=input('Press Y to confirm payment: ')
                        if cf in 'yY':
                            cur.execute(f"insert into sc_payment values('{uid}','{scid}',{payment},'{off}',{disc},'{ch}','{pid}')")
                            cn.commit()
                            print()
                            print(f'payment was made by {name} to {oname}')
                            print()
                        else:
                            print('Payment wasnt made.... ')
                if off!='Null':
                    percent=str(disc*100)+'%'
                    print('Its '+off+' your discount is ',percent)
                else:
                    print('No Discounts')
                print('payment Portal ended')
            else:
                print('INVALID CHOICE,TRY AGAIN 1/2/3/4/5/6')
            print('Press enter key to continue: ')
            ans=input()
        #customer menu ends here!!
    elif code=='d':
        entry()
        ans=''
        while ans=='':
            print('*'*90)
            print('\t\t\t\tWelcome driver!')
            print("\t\t\t\t1) Update driver details")
            print("\t\t\t\t2) Add Car")
            print('\t\t\t\t3) Add two wheelers')
            print("\t\t\t\t4) Total Amount earned from trips")
            print("\t\t\t\t5) Delete account")
            print('*'*90)
            print()
            ch=int(input("Enter Choice"))
            print()
            print()
            if ch==1:
                #driver selects the attribute he wants to change and he makes the appropriate changes
                print('*'*90)
                print("\t\t\t\tSelect the option to be updated:::")
                print("\t\t\t\t1) Name of the driver")
                print("\t\t\t\t2) Phone Number of the driver")
                print("\t\t\t\t3) Update password")
                print('*'*90)
                newch=int(input("Enter Choice"))
                if newch==1:
                    drinp=input("Enter Driver ID: ")
                    newninp=input("Enter new name: ")
                    print()
                    cur.execute("update driver set dname=%s where drid=%s",(newninp,drinp))
                    cn.commit()
                    print()
                    print("SUCCESFULLY UPDATED")
                    cur.execute("select drid,dname,dphone,rno from driver where drid=%s"%(drinp))
                    d=cur.fetchall()
                    print(tabulate(d,headers=['Driver ID','Updated Name','Phone Number',"Registration Number"],tablefmt='grid'))
                    print()
                elif newch==2:
                    drinp=input("Enter Driver ID: ")
                    newphinp=input("Enter new phone number: ")
                    print()
                    cur.execute("update driver set dphone=%s where drid=%s",(newphinp,drinp))
                    cn.commit()
                    print("SUCCESFULLY UPDATED")
                    cur.execute("select drid,dname,dphone,rno from driver where drid=%s"%(drinp))
                    d=cur.fetchall()
                    print(tabulate(d,headers=['Driver ID','Name','Updated Phone Number',"Registration Number"],tablefmt='grid'))
                    print()
                elif newch==3:
                    drinp=input("Enter Driver ID: ")
                    newpassinp=input("Enter new password: ")
                    cur.execute("update driver set passwd=%s where drid=%s",(newpassinp,drinp))
                    cn.commit()
                    print()
                    print("PASSWORD SUCCESFULLY UPDATED")
                    cur.execute("select drid,dname,dphone,rno,passwd from driver where drid=%s"%(drinp))
                    d=cur.fetchall()
                    print(tabulate(d,headers=['Driver ID','Name','Phone Number',"Registration Number",'Password'],tablefmt='grid'))
                    print()
            #option 2 add car: the driver provides details of his car and it is stored in the vehicle table
            elif ch==2:
                print("You have chosen the option to add a Car........")
                print()
                print("Please provide us with the following details::")
                print()
                regno=input("Enter Vehicle registration number: ")
                print()
                vehname=input("Enter Vehicle Name: ")
                col=input("Enter colour of the car: ")
                ac=input("Is the vehicle Air Conditioned?(Y/N): ")
                if ac in('yY'):
                    cur.execute(f"Insert into vehicle values('{regno}','{col}','AC','{vehname}')")
                    cn.commit()
                    print("Values entered successfully")
                    cur.execute(f"select * from vehicle where rno='{regno}'")
                    d=cur.fetchall()
                    print(tabulate(d,headers=["Registeration No","Colour","AC","Vehcile Name"],tablefmt='grid'))
                elif ac in('Nn'):
                    cur.execute(f"Insert into vehicle values('{regno}','{col}','NON-AC','{vehname}')")
                    cn.commit()
                    print("Values entered successfully")
                    cur.execute(f"select * from vehicle where rno='{regno}'")
                    d=cur.fetchall()
                    print(tabulate(d,headers=["Registeration No","Colour","AC","Vehcile Name"],tablefmt='grid'))
                else:
                    print("Oops... incorrect option.")
                    print("Returning to Main Menu.......")
                print()
            #two wheelers' data is stored in booked_two table
            elif ch==3:
                n=int(input('enter number of two wheelers: '))
                for i in range(n):
                    scid=input('enter vehicle id: ')
                    bname=input('enter brand name: ')
                    typ=input('Bike or scooter: ')
                    fuel=input('enter fuel type: ')
                    mname=input('enter model name: ')
                    regno=input('enter registration number: ')
                    phone=input('enter phone number: ')
                    oname=input("enter Owner's name: ")
                    cur.execute("insert into two_wheel (scid,bname,type,ftype,name,rno,phone,o_name) values (%s,%s,%s,%s,%s,%s,%s,%s)", (scid,bname,typ,fuel,mname,regno,phone,oname))
                    cn.commit()
                print('Updated Successfully!')
            
            elif ch==4:
                print("You have chosen to view Total Amount earned from trips...")
                drinp=input("Enter driver ID: ")
                cur.execute(("select drid,dname,driver.rno,sum(payment) from payment,driver where drid='%s' and payment.rno=driver.rno")%(drinp))
                d=cur.fetchall()
                print(tabulate(d,headers=["Driver Id","Driver Name","Registration Number","Total Earned"],tablefmt='grid'))
            # deletion of account the driver is displayed the confirmation message
            #after confirming it his account is deleted after entering his drid
            elif ch==5:
                print("You have chosen to delete your account...")
                op=input("Are you sure you want to delete?(Y/N):")
                if op in ('Yy'):
                    drinp=input("Enter driver ID: ")
                    #along with driver's data in driver table all other tables which reference this parent table,
                    #their data is also deleted so as to avoid error due to foreign key principle violation
                    cur.execute(f"select rno from driver where drid='{drinp}'")
                    rno=(cur.fetchone())[0]
                    cur.execute(f"delete from vehicle where rno='{rno}'")
                    cn.commit()
                    cur.execute(f"delete from payment where rno='{rno}'")
                    cn.commit()
                    cur.execute(f"delete from booked where rno='{rno}'")
                    cn.commit()
                    cur.execute(f"delete from driver where drid='{drinp}'")
                    cn.commit()
                    print("Your account and vehicle has been succesfully Deleted...")
                    print("....THANK YOU for your services....")
                else:
                    print('Your account wasnt deleted')
            else:
                print('Invalid Option Try again 1/2/3/4/5: ')
            print('Press enter key to continue: ')
            ans=input()
    else:
        print('Invalid code try again!! a/c/d')
        code=input('enter valid code: ')
        print('Press enter key to continue or press any other key: ')
        ans=input()
print('Menu is terminated')
print('*'*90)

            
                
            
                
            
            
        
        
