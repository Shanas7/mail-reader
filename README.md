# Mail reader

Your inbox in one sentence: *"You have **3 tests**, **6 questions to answer** and **3 bills to pay**. The other **14 emails** can wait."* Click any part of the sentence to see those emails, one line each. Click **More** on a line to get the details and the whole email.

It runs on your own computer. It reads one or more inboxes, hides one-time codes, sorts every email into a category and writes one line about it. When an email brings a test or assessment date, or has your candidate ID in it, you get a Windows notification, and a reminder before the day. It also keeps a list of the jobs and courses you applied for, and tells you when one accepts you, rejects you or replies. It never sends, deletes, moves or marks anything in your mailbox.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/home-dark.png">
  <img alt="Home page of the practice version: the inbox in one sentence with 7 answers to applications, 3 tests, 6 questions, 3 bills and 5 dates, a ring that says 24 of 40 emails need you, cards with the next dates, and one line per email" src="docs/home.png">
</picture>

The pictures show the practice version. Every person, company and email in them is made up.

## Try it with made-up emails

Run these in the `mail-reader` folder. The first two are needed only once.

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
.venv\Scripts\python.exe -m mailreader --demo
```

The dashboard opens at http://127.0.0.1:8031 with two practice mailboxes. Click **Check mail** to see eight new emails arrive. One has your practice ID, `AB12CD34`, and a test date, one has a form, and three are answers to applications. Nothing from the practice version is kept.

## Use it with your own mailbox

1. **Create an app password** with your mail provider. It's a separate password for one app, and you can cancel it whenever you like.
   - Gmail: turn on 2-Step Verification, then open https://myaccount.google.com/apppasswords
   - Yahoo: Account Security page
   - iCloud: account.apple.com, under Sign-In and Security
   - Zoho: turn on IMAP access in Zoho Mail settings; with two-factor on, create an application-specific password
2. **Start the mail reader:**

   ```powershell
   .venv\Scripts\python.exe -m mailreader
   ```

3. **Open Settings**, type your address and the app password, and click **Connect read-only**. The first check fetches the last 30 days, up to 2,000 emails. A full mailbox can take a few minutes.

It checks for new mail when it starts, then every 5 minutes, and when you click **Check mail**. You can change the time in Settings. To stop it, press Ctrl+C in the terminal or **Stop the mail reader** in Settings. While it's stopped, nothing is checked and no notifications appear.

**Start with Windows:** switch on **Start by itself when I sign in to Windows** in Settings. It then runs without a window, and you open it at http://127.0.0.1:8030. This adds one shortcut, `Mail reader`, to your Startup folder, which Windows also lists under Settings > Apps > Startup. If you move the project folder, switch it off and on again. If it doesn't start, the reason is in `.mail-reader\background.log` in your Windows user folder. Only one mail reader runs at a time, so starting it again just opens the page.

**More mailboxes:** fill in the same form again under **Connect another mailbox**. Each one needs its own app password. A menu at the top then lets you see one or all of them.

**AI summaries** need [Ollama](https://ollama.com) with a model such as `mistral`. The mail reader starts Ollama when it needs it. Without Ollama everything else still works.

Outlook and Hotmail don't work yet, because Microsoft needs its own sign-in. Work and college accounts work only if the administrator allows app passwords.

## What happens in a check

You only see the result on the Home page. If you want the details, **Settings > Check history** shows these six steps and the last 50 checks.

| Step | What it does | Where |
|---|---|---|
| Connect | Signs in over an encrypted connection and opens the inbox read-only | `mailbox.py` |
| Fetch | Asks only for mail newer than the last one seen, without marking it as read. Reads at most 300 KB of each email, so large attachments aren't downloaded | `mailbox.py` |
| Clean | Turns the email into plain text, removes quoted replies and hidden text, hides one-time codes, and shortens web addresses to the site name | `clean.py` |
| Sort | Gives points to each category using rules, keeps the reasons, and looks for the date of a test, meeting or deadline | `sorter.py` |
| Save | Stores the cleaned text in a database on this computer | `store.py` |
| Summarise | A model on this computer writes one sentence about each email and helps with the ones the rules were unsure about. This continues in the background after the check | `ai.py`, `helper.py` |

`checker.py` runs the steps in order and starts the automatic checks, `planner.py` puts what needs you first and writes the lines, `alerts.py` finds your IDs, keywords and forms, `applications.py` reads what an email says about an application, `tracker.py` keeps the list of them, `reminders.py` reminds you of dates, `notify.py` shows the Windows notification, `server.py` serves the dashboard, `static/` is the page itself, `startup.py` starts it with Windows, `vault.py` keeps passwords, and `demo.py` is the practice mailboxes.

## Categories

Tests and assessments, Needs reply, Meeting, Job, Bill, Newsletter and Other. Each email is in one. The ring on the Home page shows how your recent mail is divided, and the list under it opens a category. **Needs you** collects the important ones from all of them.

## Your applications

The **Applications** page lists every job, internship, course or scholarship you applied for, with what happened: Applied, Replied, Next round, Accepted or Rejected. Click **More** to see each email that led to it, with the sentence that says so.

<p>
  <img alt="Applications page: 1 accepted, 2 next round, 1 replied, 2 rejected, and the opened application at Nimbus Labs with the dates it was sent and rejected and the sentence that says so" src="docs/applications.png" width="68%">&nbsp;
  <img alt="The Home page on a narrow screen, in dark mode" src="docs/mobile.png" width="23.5%">
</p>

- **It fills itself.** An application is added when a confirmation arrives. If a place never confirms, its first answer adds it, or you add it yourself.
- **Answers often come from another address**, so the address isn't needed. An email is matched by its thread, then by the company's name and address, then by the job. If more than one application fits, the AI chooses from that list or says none of them.
- **Rules read the clear emails.** The AI on this computer reads the others. Its answer counts only if the sentence it quotes is in the email and has words that can mean a yes or a no, and if the company and job are in the email too.
- **Adverts don't count.** "Congratulations, you have been selected for 70% off" is ignored, and so are notices to a whole class, unless your ID is in the text.
- **Correct it** when it's wrong: change the company, job or status, join two entries, take an email out, or remove an entry.
- **Sent mail** is off until you switch it on, on the Applications page. It's for applications you email yourself. The app then opens your Sent folder, read-only, and keeps only the company, the job and the date.

An application keeps its dates when its emails are deleted after 90 days.

## Notifications and reminders

You get a Windows notification when a new email

- has one of **your IDs** in it, such as a candidate, registration or roll number. Capitals, spaces and dashes don't matter, and file names count, so `Admit_Card_AB12CD34.pdf` is found.
- is about a **test or assessment**. The notification says "There is a test: Mon 28 Dec, 10:30 AM".
- is an **answer to an application**: accepted, rejected, next round or a reply. A plain confirmation is added to the list without a notification.
- contains one of **your words**. Whole words and their plurals count, so `form` matches "forms" but not "information".
- has a **form**: an attached file that is called a form or that the email asks you to fill in, or a link to Google Forms, Microsoft Forms and similar sites. In Settings you can choose any attachment instead, or no forms.

**Reminders** come twice for each test, interview, meeting or deadline: at 6 PM the evening before, and on the day two hours before it starts, or at 8 AM if the email gives no time. Marking a test or meeting Done doesn't cancel its reminder. Adverts, closing dates of job adverts and deadlines in Other don't get one, unless the email asks you something or matches your alerts. If the mail reader wasn't running at that moment, the reminder comes when you start it, as long as the date hasn't passed.

- Emails already stored are marked too, without a notification. The first check of a mailbox never sends one.
- Each email gets its own notification. If more than four match in one check, the three most important get their own and the rest share one. Tests come first, then answers to applications, your IDs and your words.
- Answers that only the AI understands come a little later, when it has read the email.
- Newsletters don't set off form or test alerts, but they do match your IDs and words.
- When you add an ID, the last 30 days are read once more, because your ID may have been hidden as a one-time code.
- If notifications are switched off in Windows, a bar at the top says so. Windows' "Do not disturb" can also hide them, and the mail reader can't see that.

## What the AI may do

It has to answer with a sentence and an exact quote from the email. The mail reader checks that the quote's words are really in the email, next to each other and in the same order, and that every number in the summary is in the email too. Only punctuation may differ, and the quote you see is the email's own text. If the check fails, the summary is marked **Not verified** and isn't used for sorting. The check catches invented quotes and numbers. It can't catch every misunderstanding.

The AI only sorts emails the rules were unsure about, and those are listed under **Sorted by AI** in the group menu on the Mail page. If the rules and the AI disagree, the email stays Unsure. It never changes what you decided. Emails with one-time codes are never given to it.

## Your part

1. **Read the sentence.** It covers the last 14 days. The dates ahead are right under it.
2. **Open a line.** **More** shows the date with the words it came from, and the whole email. **Done** takes it off the page.
3. **Clear the rest.** **Clear** removes the emails in a category that don't need you, and you can undo it. It leaves the ones that do, and the ones the sorting wasn't sure about.
4. **Only a few minutes?** Press 2, 5, 10 or 20 min. You get the most important emails that fit, one at a time, with a clock. Press **Done, next** (D) or **Keep for later** (L). **Read aloud** speaks the lines.

A line is the AI's summary when it passed the check. Otherwise it's the first real sentence of the email.

An email needs you when it has points. They're fixed, not decided by AI:

| In the email | Points |
|---|---|
| One of your IDs | 60 |
| Accepted, next round, a reply, rejected | 60, 55, 45, 35 |
| One of your words | 50 |
| A test that isn't over | 45 |
| A date today or tomorrow, within 3 days, 7 days, 14 days | 45, 30, 20, 10 |
| A question for you | 40 |
| A form or attached file you asked to hear about | 25 |
| New, if it has any of the above | up to 10, one less for each day |

Reading time counts the whole email at 230 words a minute, plus 8 seconds to decide, and at most 4 minutes. The same email in two mailboxes is shown once.

- **Done** and **Clear** change nothing in your mailbox.
- **Reply in Gmail** opens the email in Gmail, because this app can't send anything. Other providers don't have a web address for a single email.
- **Change category or block sender** lets you correct the sorting. You can then choose **Always sort** to make a rule for that sender.
- **Block sender** skips someone completely. Use it for banks and anything private. `@bank.example` in Settings blocks a whole domain.

## How good is the sorting?

Measured with `mistral` on 24 made-up emails that were never used to improve the rules or the AI's instructions:

| | Right group |
|---|---|
| Rules alone | 12 of 24 (50%) |
| Rules and AI together | 20 of 24 (83%) |

The AI settled 19 emails the rules were unsure about, and 17 of those were right. So about one in ten **Sorted by AI** emails is in the wrong category. All 24 summaries passed the check. An earlier set of 24 gave the rules alone 17 (71%), which shows how much small sets vary. On the 39 emails used for improving, the score is 97%, which is flattering and not the one to quote.

Tests and assessments have their own set of 14 made-up emails, also never used for improving. The rules put 13 of the 14 in the right category and found all 9 dates. The rules before this change found 1 of the 9. Your real mail will differ.

Applications have made-up sets too. On 24 emails with new wording, rules and AI together got 18 right (75%). They found all 3 acceptances and 3 of the 4 rejections, and never took an advert or somebody else's news for yours. Of 7 answers to be matched with an application, 5 were right. Three small changes were made after that, so later scores on this set are flattering. **A rejection or a reply in unusual words can still be missed.**

```powershell
.venv\Scripts\python.exe -m tests.score_applications
```

```powershell
.venv\Scripts\python.exe -m tests.score
```

```powershell
.venv\Scripts\python.exe -m tests.score_ai
```

## Privacy and safety

- **Read-only by design.** The connection refuses every command that isn't on a short list of reading commands. A test runs the whole app and checks each command the mail server received. The app password itself could do more, so cancel it if you stop using this.
- **Nothing leaves this computer** except the connection to your mail provider. The AI runs here, and Ollama's cloud models are refused. Read aloud uses only voices installed in Windows.
- **Passwords** are kept in Windows Credential Manager.
- **Stored emails** are in `.mail-reader\mail.db` in your Windows user folder, outside this project. They are plain text, so anyone who can use your Windows account could read them. Emails older than 90 days are deleted, and Settings has a button to delete everything.
- **Emails can't give it orders.** Email text is only ever shown as plain text, and links in emails can't be clicked here. The AI can only write a summary, pick a group and say what an email means for an application; it has no way to act.
- **Notifications** show the sender and subject, also on the lock screen if Windows allows that. To give them the name "Mail reader", one entry is added to the registry for your user: `HKCU\Software\Classes\AppUserModelId\MailReader`.

## Known limits

- Only the inbox is read, and the Sent folder if you switch that on. An answer that lands in Spam isn't seen.
- An application on a website that sends no email isn't known here until you add it or an answer comes.
- The rules know English. Emails in other languages are stored, searchable and matched against your keywords, but the sorting is weaker.
- Dates such as 05/01/2027 are read day first.
- Code hiding looks for words like "verification code" near the number. A code worded in an unusual way can slip through.
- The rules can miss a question or a date, so an email that needs you can end up under "can wait". Your IDs and words are the surest way to keep something at the top.
- Attachments aren't opened. A test date that is only inside a PDF or a picture isn't found, but the email still counts if your ID is in its text or file name.
- Reminders and notifications only come while the mail reader is running.
- Read or unread is recorded when an email is fetched and isn't updated later.

## Tests

```powershell
.venv\Scripts\python.exe -W ignore -m unittest discover -t . -s tests
```

## Next

1. Outlook sign-in
2. A daily summary
