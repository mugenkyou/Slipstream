from app import lang, numbers


def test_number_words_become_digits_with_the_original_words_kept():
    assert numbers.normalize("aidu vandalu rupayalu pampu") == "₹500 (aidu vandalu rupayalu) pampu"
    assert numbers.normalize("paanch sau") == "500 (paanch sau)"
    assert numbers.normalize("rendu veyyi aidu vandalu") == "2500 (rendu veyyi aidu vandalu)"
    assert numbers.normalize("moodu laksha") == "300000 (moodu laksha)"
    assert numbers.normalize("ek lakh pachaas hazaar") == "150000 (ek lakh pachaas hazaar)"


def test_hindi_idioms_are_exact_not_approximate():
    # the first version of this module turned these into "dedh 100", "dhai 1000" and "sava 200": wrong amounts
    assert numbers.normalize("dedh sau rupaye") == "₹150 (dedh sau rupaye)"
    assert numbers.normalize("dhai hazaar") == "2500 (dhai hazaar)"
    assert numbers.normalize("sava do sau") == "125 (sava do sau)"
    assert numbers.normalize("ayidu vandalu") == "500 (ayidu vandalu)"           # spelling variants


def test_ordinary_text_and_existing_digits_are_never_changed():
    for t in ("what do you want", "open youtube", "pay 500 rupees", "padi", "ek baat", "₹500 పంపండి", "2,500.", ""):
        assert numbers.normalize(t) == t, t


def test_reply_language_follows_the_current_message():
    assert lang.detect("Open yt") == "en-IN"
    assert lang.detect("aidu vandalu entha") == "te-IN"          # romanised Telugu is Telugu, not English
    assert lang.detect("kitna paisa hai") == "hi-IN"
    assert lang.detect("నాకు డబ్బు కావాలి") == "te-IN"
    assert lang.detect("मुझे पैसे चाहिए") == "hi-IN"
    assert "CURRENT message is in English" in lang.prompt("Open yt")
    assert "Telugu" in lang.prompt("aidu vandalu entha") and "never change a number" in lang.prompt("aidu vandalu entha")
