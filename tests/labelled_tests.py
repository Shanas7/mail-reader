"""Emails for scoring how well tests and their dates are found. All invented.

TUNING was used while writing the rules. FRESH was written before the rules and
never used to change them, so FRESH is the score to quote. The moment "now" is
Wednesday 23 December 2026, 10:00.

Each entry: sender, subject, text, has an unsubscribe header, right group, right date ("-" when it isn't judged).
"""

TUNING = [
    ("Nimbus Campus <campus@nimbus.example>", "Online Assessment Invitation | Nimbus Graduate Hiring 2027",
     "Dear Candidate,\n\nCongratulations on being shortlisted for the next stage.\n\nCandidate ID: AB12CD34\nAssessment Date: 28-Dec-2026\n"
     "Reporting Time: 10:30 AM\nDuration: 90 minutes\n\nPlease keep your ID proof ready.", True, "test", "2026-12-28 10:30"),
    ("TestBay <no-reply@testbay.example>", "You have been invited to take a test by Kite Mobility",
     "Hi,\n\nKite Mobility has invited you to a coding test. The test will be active from 27 December 2026, 9:00 AM to 29 December 2026, 9:00 PM.\n\nAll the best!",
     True, "test", "2026-12-27 09:00"),
    ("Exam Cell <exams@college.example>", "Semester six: hall tickets",
     "The semester examinations start on Monday, 11 January 2027 at 9.30 am. Download your hall ticket from the portal.", False, "test", "2027-01-11 09:30"),
    ("Orchid Retail Hiring <hiring@orchidretail.example>", "Complete your assessment",
     "Thank you for applying. Please complete the aptitude assessment within 48 hours of receiving this email.", True, "test", "2026-12-25 10:00"),
    ("TestBay <no-reply@testbay.example>", "Reminder: your test expires soon",
     "Your SQL skills test expires on 26 Dec 2026 at 11:59 PM. You have not started yet.", True, "test", "2026-12-26 23:59"),
    ("Scholarship Board <no-reply@scholarboard.example>", "Registration successful",
     "You are registered for the National Scholarship Aptitude Test.\nRegistration number: 2026114477\nExam date: 17/01/2027\nExam time: 14:00 to 16:00\nCentre: Kochi",
     False, "test", "2027-01-17 14:00"),
    ("PrepMate <hello@prepmate.example>", "Crack any aptitude test in 30 days", "Our new course starts on 1 January 2027. 50% off until Sunday.", True, "newsletter", "-"),
    ("GitForge <notifications@gitforge.example>", "[mail-reader] Tests passed", "All 87 tests passed on main.", False, "other", "-"),
    ("City Lab <reports@citylab.example>", "Your blood test report is ready", "Dear patient, your test report can be collected at the lab from 9 am.", False, "other", "-"),
    ("CareerPort <alerts@careerport.example>", "5 jobs that match your profile", "QA Test Engineer at Kite. Test Analyst at Nimbus.", True, "job", "-"),
    ("Placement Cell <placement@college.example>", "Drive update: Tarang Analytics",
     "Round 1 (online aptitude test) is scheduled on 30th December, 2026 from 2 PM to 3:30 PM. Round 2 (interview) will be on 4th January.",
     False, "test", "2026-12-30 14:00"),
    ("Nimbus Campus <campus@nimbus.example>", "Results of your assessment",
     "Thank you for taking the assessment on 18 December 2026. You did not clear this round.", False, "test", None),
]

FRESH = [
    ("Lakeview Talent <talent@lakeview.example>", "Action required: Technical Assessment for Graduate Engineer Trainee",
     "Hello,\n\nYour technical assessment has been scheduled.\n\nDate : 2 January 2027\nTime : 11:00 AM IST\nMode : Online, proctored\nTest login ID : AB12CD34\n\n"
     "Log in 15 minutes early.", True, "test", "2027-01-02 11:00"),
    ("HireGrid <noreply@hiregrid.example>", "Bluefin has sent you an assessment",
     "You've been invited to complete the Data Analyst Assessment. The link is valid till 31 Dec 2026, 6:00 PM. It takes about 75 minutes.",
     True, "test", "2026-12-31 18:00"),
    ("Prof. Latha <latha@college.example>", "Internal test on Friday", "The second internal test is on Friday at 10 am in Room 204. Chapters three to five.",
     False, "test", "2026-12-25 10:00"),
    ("National Skills Board <no-reply@skillsboard.example>", "Admit card released",
     "The admit card for the Data Skills Examination is now available. The examination will be held on Sunday, January 24, 2027. Reporting time is 8:15 AM.",
     True, "test", "2027-01-24 08:15"),
    ("Riverside Placement Cell <placement@riverside.example>", "Harbour Tech: coding round",
     "Shortlisted students must attend the coding round on 29.12.2026 at 3.00 PM in Lab 2.", False, "test", "2026-12-29 15:00"),
    ("Kestrel Labs <people@kestrel.example>", "Take-home challenge",
     "Thanks for talking to us. We have sent you a HackerRank challenge. You have 3 days to finish it.", False, "test", "2026-12-26"),
    ("TalentBridge <mail@talentbridge.example>", "Your slot is confirmed",
     "Your slot for the English proficiency test is confirmed for 05-01-2027, 04:00 PM - 05:00 PM.", True, "test", "2027-01-05 16:00"),
    ("City Driving School <desk@citydriving.example>", "Driving test booked",
     "Your driving test is booked for 8 January 2027 at 7 am. Bring your learner's licence.", False, "test", "2027-01-08 07:00"),
    ("Orchid Retail Hiring <hiring@orchidretail.example>", "Rescheduled: online test",
     "The online test planned for 28 December has been moved to 3 January 2027, 10 AM.", False, "test", "2027-01-03 10:00"),
    ("ExamPrep Daily <news@examprep.example>", "Free mock test this weekend", "Try 500 practice questions. Join before Sunday and save 40%.", True, "newsletter", "-"),
    ("Dev Digest <digest@devdigest.example>", "How to test data pipelines", "Three ways to write better tests and one story about a failed exam.", True, "newsletter", "-"),
    ("Vayu Labs <results@vayulabs.example>", "Covid test result", "Your test result is negative. No further action is needed.", False, "other", "-"),
    ("WorkFinder <jobs@workfinder.example>", "New openings near you: Test Engineer", "Test Engineer, Kochi. Assessment Specialist, Remote. Apply by 30 December 2026.", True, "job", "-"),
    ("Food Club <club@food.example>", "Taste test evening", "Join us for a taste test meeting on 2 January at 5 pm.", False, "meeting", "-"),
]
