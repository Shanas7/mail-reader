"""Emails for scoring the sorting rules. Invented, and kept apart from the practice mailbox.

TUNING was used to improve the rules (first attempt: 31 of 39 right), so its
score is flattering. FRESH was written after the rules were finished and never
used to change them: that is the score to quote. If you change a rule because
of an email in FRESH, move it to TUNING and write new ones.

Each entry: sender, subject, text, has an unsubscribe header, right group, asks for a reply.
"""

TUNING = [
    # needs reply
    ("Ravi <ravi@studio.example>", "Logo files", "Hey, which version of the logo did you want on the banner? I have three here.", False, "needs_reply", True),
    ("Sneha <sneha@family.example>", "Amma's birthday", "What do you think about a small lunch at home? Tell me what to bring.", False, "needs_reply", True),
    ("Joseph T <joseph@college.example>", "Lab record", "Please send me your lab record before Monday so I can sign it.", False, "needs_reply", True),
    ("Landlord <george@homes.example>", "Kitchen tap", "The plumber can come on Tuesday morning. Will someone be at home?", False, "needs_reply", True),
    ("Divya <divya@northlake.example>", "Access to the sheet", "I can't open the sales sheet. Can you give me edit access?", False, "needs_reply", True),
    ("Imran <imran@northlake.example>", "Quick question", "Did the March export include cancelled orders? The totals look off by two hundred.", False, "needs_reply", True),
    ("Alumni desk <alumni@college.example>", "Your profile", "We are updating the alumni book. Kindly fill in your current city and employer and send it back.", False, "needs_reply", True),
    # meeting
    ("Divya <divya@northlake.example>", "Planning meeting on Monday", "Let's go through the January plan. Room 2, 10:30 am.", False, "meeting", False),
    ("Calendar <calendar-notification@suite.example>", "Reminder: 1:1 with Priya", "Tomorrow 15:00 to 15:30. Join by video link.", False, "meeting", False),
    ("City Hospital <no-reply@cityhospital.example>", "Appointment confirmed", "Your appointment with Dr. Thomas is confirmed for 4 January 2027 at 10:15 am.", False, "meeting", False),
    ("Priya <priya@northlake.example>", "Rescheduled: design review", "Moving the design review to Wednesday at 2 pm. Same link.", False, "meeting", False),
    ("Imran <imran@northlake.example>", "Catch-up next week?", "Are you free for a short catch-up on Tuesday afternoon?", False, "meeting", True),
    ("School office <office@school.example>", "Parent-teacher meeting", "The parent-teacher meeting is on Saturday from 9 am. Please be on time.", False, "meeting", False),
    # job
    ("Kite Mobility <careers@kite.example>", "Next steps for the Analyst role", "Thanks for speaking with us. We'd like you to meet the team lead for a second interview.", False, "job", False),
    ("Greenhouse <no-reply@greenhouse.example>", "Thank you for applying to Lakeview", "We have your application and will be in touch if there's a match.", False, "job", False),
    ("Neha S <neha@searchpartners.example>", "Data analyst opening in Bengaluru", "I'm a recruiter working with a retail company. Would you be open to a short chat about the role?", False, "job", True),
    ("Harbour Tech <hr@harbourtech.example>", "Offer letter", "Congratulations! Please find your offer letter attached. Kindly sign and return it by 2 January 2027.", False, "job", True),
    ("Lakeview <jobs@lakeview.example>", "Regarding your candidature", "We regret to inform you that you were not selected for this position.", False, "job", False),
    ("CareerPort <alerts@careerport.example>", "5 roles picked for you", "Data Analyst at Nimbus. BI Developer at Kite. Apply today.", True, "job", False),
    ("Assessments <tests@codetrial.example>", "You're invited to an online assessment", "Tarang Analytics has invited you to take a 60-minute SQL test as part of their hiring process.", False, "test", False),
    # bill
    ("AquaCity <noreply@aquacity.example>", "Water charges for November", "Amount payable: Rs. 312. Last date for payment: 30 December 2026.", False, "bill", False),
    ("StreamNest <billing@streamnest.example>", "Your subscription renews soon", "Your plan renews on 3 January 2027 for ₹199.", False, "bill", False),
    ("Coastal Bank Cards <statements@coastalcards.example>", "Credit card statement is ready", "Total due Rs 8,210.50, minimum due Rs 420. Pay by 5 January 2027.", False, "bill", False),
    ("Metro Broadband <care@metrobroadband.example>", "Payment failed", "We couldn't charge your card for Rs. 799. Update your payment method to stay connected.", False, "bill", False),
    ("PixelHost <accounts@pixelhost.example>", "Receipt #88213", "Thanks! We've charged $12.00 to your card.", False, "bill", False),
    ("Ravi <ravi@studio.example>", "Invoice for the banner work", "Hi, attached is my invoice for the banner, Rs. 3,500. Bank details are inside.", False, "bill", False),
    # newsletter
    ("Kochi Runs <hello@kochiruns.example>", "Your weekly running notes", "Three easy routes, one hard one, and a playlist.", True, "newsletter", False),
    ("ShopLane <deals@shoplane.example>", "Flat 60% off ends tonight", "Hurry! Don't miss the best deals of the season.", True, "newsletter", False),
    ("TravelBug <hello@travelbug.example>", "Where will you go in 2027?", "Ten quiet places by the sea. Book early and save.", True, "newsletter", False),
    ("DevNotes <digest@devnotes.example>", "Top posts for you this week", "How we made our tests twice as fast. A short history of CSV.", True, "newsletter", False),
    ("Museum of Maps <news@mapsmuseum.example>", "January at the museum", "New exhibition, late openings, and a workshop for children. View in browser.", False, "newsletter", False),
    ("LearnLoop <team@learnloop.example>", "We've added 12 new lessons", "Can you finish one this week? Start with probability.", True, "newsletter", False),
    # other
    ("ParcelGo <track@parcelgo.example>", "Out for delivery", "Your parcel will arrive today between 2 and 5.", False, "other", False),
    ("Account team <no-reply@notesapp.example>", "New sign-in to your account", "We noticed a new sign-in from Windows. If this was you, no action is needed.", False, "other", False),
    ("Coastal Bank <alerts@coastalbank.example>", "OTP for your transaction", "553201 is your OTP for a payment of Rs. 1,200. Do not share it with anyone.", False, "other", False),
    ("Sneha <sneha@family.example>", "Photos", "Here are the photos from Sunday. The one by the lake is my favourite.", False, "other", False),
    ("GitForge <notifications@gitforge.example>", "[mail-reader] Build passed", "All checks passed on main.", False, "other", False),
    ("College library <library@college.example>", "Holiday hours", "The library is closed from 24 December to 1 January.", False, "other", False),
    ("Farhan <farhan.k@mailbox.example>", "Reached home", "Got in at nine, all good. Great trip!", False, "other", False),
]

FRESH = [
    ("Kavya <kavya@northlake.example>", "Slides for Friday", "I've finished my half of the slides. Would you add the charts to yours tonight?", False, "needs_reply", True),
    ("Uncle Thomas <thomas@family.example>", "Your new address", "We want to post you a parcel. Send me your address and phone number.", False, "needs_reply", True),
    ("Prof. Latha <latha@college.example>", "Dataset for the paper", "Where did the 2024 file come from? The reviewers have asked about it.", False, "needs_reply", True),
    ("Nikhil <nikhil@mailbox.example>", "Bike", "Still selling the bike? I can pay this week.", False, "needs_reply", True),
    ("Kavya <kavya@northlake.example>", "Standup moved", "Standup is at 9:45 from tomorrow, same room.", False, "meeting", False),
    ("Smile Dental <hello@smiledental.example>", "See you soon", "Your check-up is booked for 7 January 2027 at 5:30 pm with Dr. Rao.", False, "meeting", False),
    ("Prof. Latha <latha@college.example>", "Project discussion", "Let us meet on Thursday at 3 pm in my office to go over chapter two.", False, "meeting", False),
    ("Events <events@datakochi.example>", "Webinar: forecasting for beginners", "Starts Saturday at 6 pm. Your joining link is below.", False, "meeting", False),
    ("Nimbus People Team <people@nimbus.example>", "Thanks for your interest in Nimbus", "Your profile stood out. We would like to schedule an interview next week. Which days suit you?", False, "job", True),
    ("Bluefin <no-reply@bluefin.example>", "Application received: BI Developer", "This is to confirm that your resume has reached us.", False, "job", False),
    ("Orchid Retail <hr@orchidretail.example>", "Documents before joining", "Welcome aboard! Before your first day, please share copies of your certificates.", False, "job", True),
    ("WorkFinder <jobs@workfinder.example>", "New openings near you", "Reporting Analyst, Kochi. Data Associate, Remote. See all vacancies.", True, "job", False),
    ("GasLine <bills@gasline.example>", "Your gas bill is ready", "You owe Rs. 640. Pay before 31 December 2026.", False, "bill", False),
    ("Hostel office <office@hostel.example>", "Rent for January", "January rent of Rs 5,500 is due on the 5th. Please pay at the office or online.", False, "bill", False),
    ("Apex Cards <no-reply@apexcards.example>", "Payment received", "Thank you. We received Rs. 2,000 towards your card.", False, "bill", False),
    ("DomainDock <renewals@domaindock.example>", "Your domain expires in 10 days", "Renew now for $11.99 to keep your website online.", False, "bill", False),
    ("Plate & Spoon <hello@platespoon.example>", "Three soups for cold evenings", "Plus a reader's recipe for jackfruit curry.", True, "newsletter", False),
    ("RunFast <store@runfast.example>", "New shoes are here", "Be the first to try them. Free delivery this weekend.", True, "newsletter", False),
    ("AI Roundup <editor@airoundup.example>", "This week in machine learning", "Five papers, two tools and one opinion.", True, "newsletter", False),
    ("Civic Forum <updates@civicforum.example>", "December update", "Read about the new park, the bus routes and the book drive. Unsubscribe here.", False, "newsletter", False),
    ("PhotoVault <no-reply@photovault.example>", "Your export is ready", "Your files are ready to download for the next 7 days.", False, "other", False),
    ("Passport help <no-reply@passporthelp.example>", "File number assigned", "Your file number is PK20331. Keep it safe.", False, "other", False),
    ("Kavya <kavya@northlake.example>", "Good news", "The client loved the dashboard. Well done, everyone.", False, "other", False),
    ("Signin <no-reply@bluefin.example>", "Use 771204 to sign in", "Enter this code to finish signing in. Your login code is 771204.", False, "other", False),
]

# Written before the AI prompt was finished, and used only to score rules and AI together.
FRESH_AI = [
    ("Meenakshi <meenakshi@mailbox.example>", "Recipe", "You promised me the fish curry recipe. I'm cooking on Sunday, so before then if possible.", False, "needs_reply", True),
    ("Basil <basil@northlake.example>", "Old laptop", "Is the grey laptop in the cupboard yours? If not I'll give it to the new intern.", False, "needs_reply", True),
    ("Aunt Rosy <rosy@family.example>", "Train timing", "Which train are you taking on the 28th? I'll come to the station.", False, "needs_reply", True),
    ("Class rep <rep@college.example>", "Lab swap", "Two of us want to change to the morning lab. Would you mind swapping with me?", False, "needs_reply", True),
    ("Placement cell <placement@college.example>", "Campus drive: Orchid Retail", "Orchid Retail is hiring final-year students. Fill in the attached form by 29 December 2026 to take part.", False, "job", False),
    ("Riverside HR <hr@riverside.example>", "Your first day", "We are happy to have you with us. Report to reception at 9 am on 4 January 2027 with your ID proof.", False, "job", False),
    ("TalentBridge <mail@talentbridge.example>", "Profile viewed by 3 employers", "Three companies looked at your profile this week. Complete it to be found more often.", True, "job", False),
    ("Kestrel Labs <no-reply@kestrel.example>", "Status of your submission", "The team has reviewed your take-home task and would like to speak with you.", False, "job", False),
    ("Exam cell <exams@college.example>", "Seminar hall booking", "Your seminar is fixed for 5 January 2027, 11 am, in Hall B. Bring your slides on a USB drive.", False, "meeting", False),
    ("Vet clinic <hello@pawsvet.example>", "Bruno's vaccination", "Bruno is booked in on Monday at 4:15 pm. Please bring his card.", False, "meeting", False),
    ("Basil <basil@northlake.example>", "Tomorrow", "Can we talk at 5 instead of 4? The client is running late.", False, "meeting", True),
    ("Yoga studio <desk@calmyoga.example>", "Class timing change", "From January the evening class starts at 6:30 pm instead of 7.", False, "meeting", False),
    ("Hillview Apartments <office@hillview.example>", "Maintenance for the quarter", "The quarterly maintenance of Rs. 4,200 can be paid at the office until 10 January 2027.", False, "bill", False),
    ("PhoneCo <no-reply@phoneco.example>", "Recharge successful", "Your recharge of Rs 299 is done. Valid for 28 days.", False, "bill", False),
    ("College accounts <accounts@college.example>", "Semester fee", "The fee for semester six is Rs. 18,500. The portal closes on 2 January 2027.", False, "bill", False),
    ("Ledgerly <team@ledgerly.example>", "We couldn't renew your plan", "Your card was declined. Your plan stops in 3 days unless you update it.", False, "bill", False),
    ("Garden Post <hello@gardenpost.example>", "What to plant in January", "Tomatoes, spinach, and a word about patience.", True, "newsletter", False),
    ("PixelCam <news@pixelcam.example>", "Meet the new PixelCam 4", "Sharper photos in low light. Order today and get a free case.", True, "newsletter", False),
    ("Startup Letters <editor@startupletters.example>", "The founder who said no", "A long read about turning down money, and three short links.", True, "newsletter", False),
    ("Bookmarkly <hello@bookmarkly.example>", "Your year in reading", "You saved 212 articles in 2026. See your top topics.", True, "newsletter", False),
    ("Hostel warden <warden@hostel.example>", "Water supply", "There will be no water between 10 am and noon tomorrow because of tank cleaning.", False, "other", False),
    ("Basil <basil@northlake.example>", "Thanks!", "The notes you shared saved my evening. I owe you a coffee.", False, "other", False),
    ("CloudBox <security@cloudbox.example>", "Password changed", "Your password was changed today at 10:12. If this wasn't you, contact support.", False, "other", False),
    ("QuickPost <track@quickpost.example>", "We missed you", "We tried to deliver your parcel today. We will try again tomorrow.", False, "other", False),
]
