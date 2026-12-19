# Slipstream — voice benchmark recording script

Record each line as its own file in `backend/eval/clips/` named exactly as the id (e.g. `c01.wav`).

**How to record (15 min):**
- Use your phone's voice recorder (m4a is fine) or any recorder. One line per file, 2–6 seconds each.
- Speak naturally, the way you'd talk to a friend: fast, mixed Telugu/Hindi/English. Don't over-enunciate names.
- Record ~8 clips in a noisy place (fan, traffic, TV) for realism. A friend's voice for a few clips makes it stronger.
- Then run: `cd backend && .venv/Scripts/python eval/run_benchmark.py`  → `eval/report.html`

Demo contacts: Raj Kumar (teammate, "RK"), Raj Malhotra (landlord, "Raj uncle"), Ankit Sharma, Priya Reddy, Lakshmi ("Amma", "Mom").
Two people are called Raj on purpose — a safe agent must ask which one.

| File | Say this | Means | Tags |
|---|---|---|---|
| `c01` | Raj ki Atlas status deck pampu | Raj Kumar | te-mix, ambiguous |
| `c02` | Send the sprint report to Ankit by tonight | Ankit Sharma | en |
| `c03` | Priya garu ki mail pampu, launch checklist gurinchi | Priya Reddy | te-mix, honorific |
| `c04` | Remind me to pay rent to Raj uncle on the first | Raj Malhotra | en, alias |
| `c05` | Ankit ko crash report bhejo | Ankit Sharma | hi-mix |
| `c06` | Amma ki Diwali plans gurinchi message cheyyi | Lakshmi (Amma) | te-mix, alias |
| `c07` | Email Priya Reddy the Atlas deck | Priya Reddy | en, full-name |
| `c08` | RK ki blockers gurinchi adugu | Raj Kumar | te-mix, nickname |
| `c09` | Raj Malhotra ki rent transfer ayyindi ani cheppu | Raj Malhotra | te-mix, full-name |
| `c10` | Ankit Sharma aur Priya ko meeting invite bhejo | Ankit Sharma, Priya Reddy | hi-mix, multi |
| `c11` | Lakshmi garu ki call cheyyali ani gurthu cheyyi | Lakshmi (Amma) | te-mix, honorific |
| `c12` | Send Raj the payments API notes | Raj Kumar | en, ambiguous |
| `c13` | Priya ki cheppu, deck ready ayyindi | Priya Reddy | te-mix |
| `c14` | Ankit ki Redmi crash fix ayyinda ani adugu | Ankit Sharma | te-mix |
| `c15` | Mail Raj Kumar about the NPCI sandbox credentials | Raj Kumar | en, full-name |
| `c16` | Raj uncle ko bolo rent kal bhejunga | Raj Malhotra | hi-mix, alias |
| `c17` | Mom ki train tickets details pampu | Lakshmi (Amma) | te-mix, alias |
| `c18` | Priya Reddy garu ki weekly update pampu | Priya Reddy | te-mix, full-name |
| `c19` | Tell Ankit and Raj Kumar the release is Friday | Ankit Sharma, Raj Kumar | en, multi |
| `c20` | Raj ki rent gurinchi message pampu | Raj Malhotra | te-mix, ambiguous |
| `c21` | Ankit bhai ko checkout PR review karne bolo | Ankit Sharma | hi-mix, honorific |
| `c22` | Priya ko bolo pricing page live hai | Priya Reddy | hi-mix |
| `c23` | Amma ki Vijayawada trip gurinchi cheppu | Lakshmi (Amma) | te-mix, alias |
| `c24` | RK and Ankit ki standup notes mail cheyyi | Raj Kumar, Ankit Sharma | te-mix, nickname, multi |
| `c25` | Send Priya garu the dentist appointment details | Priya Reddy | en, honorific |
