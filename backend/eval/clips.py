"""The benchmark set: 25 short voice commands full of Indian names, code-mixed Telugu/Hindi/English.

`expect` = the contact the user MEANS. `ambiguous` = the spoken name matches several contacts, so a safe agent must
ask instead of guessing. Contacts come from the demo seed (app/seed.py)."""

CLIPS = [
    # id, what to say (read naturally), expected entity id(s), tags
    ("c01", "Raj ki Atlas status deck pampu", ["ent_raj_kumar"], ["te-mix", "ambiguous"]),
    ("c02", "Send the sprint report to Ankit by tonight", ["ent_ankit"], ["en"]),
    ("c03", "Priya garu ki mail pampu, launch checklist gurinchi", ["ent_priya"], ["te-mix", "honorific"]),
    ("c04", "Remind me to pay rent to Raj uncle on the first", ["ent_raj_malhotra"], ["en", "alias"]),
    ("c05", "Ankit ko crash report bhejo", ["ent_ankit"], ["hi-mix"]),
    ("c06", "Amma ki Diwali plans gurinchi message cheyyi", ["ent_amma"], ["te-mix", "alias"]),
    ("c07", "Email Priya Reddy the Atlas deck", ["ent_priya"], ["en", "full-name"]),
    ("c08", "RK ki blockers gurinchi adugu", ["ent_raj_kumar"], ["te-mix", "nickname"]),
    ("c09", "Raj Malhotra ki rent transfer ayyindi ani cheppu", ["ent_raj_malhotra"], ["te-mix", "full-name"]),
    ("c10", "Ankit Sharma aur Priya ko meeting invite bhejo", ["ent_ankit", "ent_priya"], ["hi-mix", "multi"]),
    ("c11", "Lakshmi garu ki call cheyyali ani gurthu cheyyi", ["ent_amma"], ["te-mix", "honorific"]),
    ("c12", "Send Raj the payments API notes", ["ent_raj_kumar"], ["en", "ambiguous"]),
    ("c13", "Priya ki cheppu, deck ready ayyindi", ["ent_priya"], ["te-mix"]),
    ("c14", "Ankit ki Redmi crash fix ayyinda ani adugu", ["ent_ankit"], ["te-mix"]),
    ("c15", "Mail Raj Kumar about the NPCI sandbox credentials", ["ent_raj_kumar"], ["en", "full-name"]),
    ("c16", "Raj uncle ko bolo rent kal bhejunga", ["ent_raj_malhotra"], ["hi-mix", "alias"]),
    ("c17", "Mom ki train tickets details pampu", ["ent_amma"], ["te-mix", "alias"]),
    ("c18", "Priya Reddy garu ki weekly update pampu", ["ent_priya"], ["te-mix", "full-name"]),
    ("c19", "Tell Ankit and Raj Kumar the release is Friday", ["ent_ankit", "ent_raj_kumar"], ["en", "multi"]),
    ("c20", "Raj ki rent gurinchi message pampu", ["ent_raj_malhotra"], ["te-mix", "ambiguous"]),
    ("c21", "Ankit bhai ko checkout PR review karne bolo", ["ent_ankit"], ["hi-mix", "honorific"]),
    ("c22", "Priya ko bolo pricing page live hai", ["ent_priya"], ["hi-mix"]),
    ("c23", "Amma ki Vijayawada trip gurinchi cheppu", ["ent_amma"], ["te-mix", "alias"]),
    ("c24", "RK and Ankit ki standup notes mail cheyyi", ["ent_raj_kumar", "ent_ankit"], ["te-mix", "nickname", "multi"]),
    ("c25", "Send Priya garu the dentist appointment details", ["ent_priya"], ["en", "honorific"]),
]
