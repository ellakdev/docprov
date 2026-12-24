# SPDX-License-Identifier: EUPL-1.2
"""Fictional companies and people with valid Greek identifiers. Nothing here is real."""
import datetime as dt

from stdnum import iban as std_iban
from stdnum.gr import vat as gr_vat

REFERENCE_DATE = dt.date(2026, 12, 17)  # "today" for every validity label

REFERENCE_COMPANY = {
    "legal_name": "ΣΥΝΘΕΤΙΚΗ ΕΤΑΙΡΕΙΑ ΔΟΚΙΜΩΝ Α.Ε.",
    "legal_name_en": "SYNTHETIKI ETAIREIA DOKIMON S.A.",
    "legal_name_long": "ΣΥΝΘΕΤΙΚΗ ΕΤΑΙΡΕΙΑ ΔΟΚΙΜΩΝ ΑΝΩΝΥΜΗ ΕΤΑΙΡΕΙΑ",
    "distinctive_title": "ΣΥΝΘΕΤΙΚΗ ΔΟΚΙΜΩΝ",
    "legal_form": "ΑΕ",
    "afm": "998877666",
    "doy": "ΚΕΦΟΔΕ ΑΤΤΙΚΗΣ",
    "gemi": "999999901000",
    "address": "ΟΔΟΣ ΔΟΚΙΜΩΝ 1, 10000 ΑΘΗΝΑ",
    "address_en": "1 DOKIMON STREET, 10000 ATHENS",
    "registration_date": dt.date(2015, 3, 2),
    "capital": "100.000,00",
}

MALE = ["Γεώργιος", "Ιωάννης", "Κωνσταντίνος", "Δημήτριος", "Νικόλαος", "Παναγιώτης", "Βασίλειος",
        "Χρήστος", "Αθανάσιος", "Μιχαήλ", "Ευάγγελος", "Σπυρίδων", "Αντώνιος", "Θεόδωρος", "Ανδρέας"]
FEMALE = ["Μαρία", "Ελένη", "Αικατερίνη", "Βασιλική", "Σοφία", "Αγγελική", "Γεωργία", "Δήμητρα",
          "Κωνσταντίνα", "Παναγιώτα", "Ειρήνη", "Ευαγγελία", "Χριστίνα", "Αναστασία", "Ιωάννα"]
SURNAME_M = ["Παπαδόπουλος", "Βλάχος", "Αγγελόπουλος", "Νικολάου", "Γεωργίου", "Μακρής", "Οικονόμου",
             "Δημητρίου", "Κωνσταντίνου", "Ζαχαρίου", "Λαμπράκης", "Σταθόπουλος", "Πετρίδης", "Ραφτόπουλος",
             "Χατζηδάκης", "Τσακίρης", "Φωτίου", "Καραγιάννης", "Μαυρίδης", "Ξενάκης"]


def female_surname(s):
    if s.endswith("ος"):
        return s[:-2] + "ου"
    if s.endswith("ης"):
        return s[:-2] + "η"
    if s.endswith("άς"):
        return s[:-2] + "ά"
    return s


STREETS = ["Ερμού", "Σταδίου", "Πανεπιστημίου", "Ακαδημίας", "Πατησίων", "Κηφισίας", "Μεσογείων",
           "Αλεξάνδρας", "Συγγρού", "Αθηνάς", "Τσιμισκή", "Εγνατίας", "Κορίνθου", "Μαιζώνος"]
CITIES = [("ΑΘΗΝΑ", "105"), ("ΑΘΗΝΑ", "106"), ("ΑΘΗΝΑ", "114"), ("ΘΕΣΣΑΛΟΝΙΚΗ", "546"),
          ("ΠΑΤΡΑ", "262"), ("ΗΡΑΚΛΕΙΟ", "712"), ("ΛΑΡΙΣΑ", "412"), ("ΧΑΛΑΝΔΡΙ", "152"), ("ΠΕΙΡΑΙΑΣ", "185")]
DOY = ["ΚΕΦΟΔΕ ΑΤΤΙΚΗΣ", "Α' ΑΘΗΝΩΝ", "ΙΓ' ΑΘΗΝΩΝ", "ΦΑΕ ΑΘΗΝΩΝ", "Δ' ΘΕΣΣΑΛΟΝΙΚΗΣ",
       "ΦΑΕ ΘΕΣΣΑΛΟΝΙΚΗΣ", "Α' ΠΑΤΡΩΝ", "ΗΡΑΚΛΕΙΟΥ", "ΧΑΛΑΝΔΡΙΟΥ", "Α' ΠΕΙΡΑΙΑ"]
WORD1 = ["ΑΙΓΑΙΟ", "ΟΛΥΜΠΟΣ", "ΠΗΓΑΣΟΣ", "ΚΥΚΛΑΔΙΚΗ", "ΔΕΛΦΙΝΙ", "ΑΚΡΟΠΟΛΙΣ", "ΘΑΛΗΣ", "ΑΡΚΤΟΣ",
         "ΖΕΦΥΡΟΣ", "ΑΣΤΕΡΙΑ", "ΙΩΝΙΚΗ", "ΠΑΝΔΩΡΑ", "ΚΑΣΤΑΛΙΑ", "ΜΕΛΙΣΣΑ", "ΔΩΡΙΚΗ"]
WORD2 = ["ΤΕΧΝΙΚΗ", "ΕΜΠΟΡΙΚΗ", "ΠΛΗΡΟΦΟΡΙΚΗ", "ΚΑΤΑΣΚΕΥΑΣΤΙΚΗ", "ΣΥΜΒΟΥΛΕΥΤΙΚΗ", "ΝΑΥΤΙΛΙΑΚΗ",
         "ΤΡΟΦΙΜΩΝ", "ΕΝΕΡΓΕΙΑΚΗ", "ΛΟΓΙΣΜΙΚΟΥ", "ΜΕΤΑΦΟΡΙΚΗ"]
FORMS = [("ΑΕ", "Α.Ε.", "ΑΝΩΝΥΜΗ ΕΤΑΙΡΕΙΑ", "S.A."), ("ΙΚΕ", "Ι.Κ.Ε.", "ΙΔΙΩΤΙΚΗ ΚΕΦΑΛΑΙΟΥΧΙΚΗ ΕΤΑΙΡΕΙΑ", "P.C."),
         ("ΕΠΕ", "Ε.Π.Ε.", "ΕΤΑΙΡΕΙΑ ΠΕΡΙΟΡΙΣΜΕΝΗΣ ΕΥΘΥΝΗΣ", "LTD"), ("ΟΕ", "Ο.Ε.", "ΟΜΟΡΡΥΘΜΗ ΕΤΑΙΡΕΙΑ", "G.P.")]
ROLES = ["Διαχειριστής", "Πρόεδρος και Διευθύνων Σύμβουλος", "Αντιπρόεδρος", "Διευθύνων Σύμβουλος", "Μέλος Δ.Σ."]
ROLES_EN = {"Διαχειριστής": "Administrator", "Πρόεδρος και Διευθύνων Σύμβουλος": "Chairman and CEO",
            "Αντιπρόεδρος": "Vice Chairman", "Διευθύνων Σύμβουλος": "Managing Director", "Μέλος Δ.Σ.": "Board Member"}

_TR = {"α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th", "ι": "i", "κ": "k",
       "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p", "ρ": "r", "σ": "s", "ς": "s", "τ": "t",
       "υ": "y", "φ": "f", "χ": "ch", "ψ": "ps", "ω": "o", "ά": "a", "έ": "e", "ή": "i", "ί": "i", "ό": "o",
       "ύ": "y", "ώ": "o", "ϊ": "i", "ϋ": "y", "ΐ": "i", "ΰ": "y"}


def translit(s):
    """ELOT 743-like simplified transliteration (enough for test data)."""
    s = s.replace("ου", "ou").replace("ΟΥ", "OU").replace("Ου", "Ou")
    out = []
    for ch in s:
        low = ch.lower()
        if low in _TR:
            t = _TR[low]
            out.append(t.upper() if ch.isupper() and ch != low else t)
        else:
            out.append(ch)
    r = "".join(out)
    return r.upper() if s.isupper() else r


def afm(rng, valid=True):
    body = "".join(str(rng.randint(0, 9)) for _ in range(8))
    if body[0] == "0":
        body = "1" + body[1:]
    check = gr_vat.calc_check_digit(body)
    if not valid:
        check = str((int(check) + rng.randint(1, 9)) % 10)
    return body + check


def luhn_check(num):
    total = 0
    for i, d in enumerate(reversed(num)):
        n = int(d)
        if i % 2 == 0:
            n *= 2
            n = n - 9 if n > 9 else n
        total += n
    return str((10 - total % 10) % 10)


def amka(rng, birth):
    body = birth.strftime("%d%m%y") + "".join(str(rng.randint(0, 9)) for _ in range(4))
    return body + luhn_check(body)


def id_card(rng):
    letters = "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧ"
    return rng.choice(letters) + rng.choice(letters) + " " + "".join(str(rng.randint(0, 9)) for _ in range(6))


def rand_date(rng, start, end):
    return start + dt.timedelta(days=rng.randint(0, (end - start).days))


def person(rng):
    male = rng.random() < 0.55
    first = rng.choice(MALE if male else FEMALE)
    sm = rng.choice(SURNAME_M)
    surname = sm if male else female_surname(sm)
    birth = rand_date(rng, dt.date(1950, 1, 1), dt.date(2000, 12, 31))
    city, zp = rng.choice(CITIES)
    street = f"{rng.choice(STREETS)} {rng.randint(1, 180)}"
    return {
        "first_name": first, "surname": surname,
        "father_name": rng.choice(MALE), "mother_name": rng.choice(FEMALE),
        "father_surname": sm,
        "birth_date": birth, "birth_place": rng.choice(CITIES)[0],
        "id_card": id_card(rng), "afm": afm(rng), "amka": amka(rng, birth),
        "address": f"{street}, {zp}{rng.randint(10, 99)} {city}",
        "street": street, "city": city,
        "email": f"{translit(first).lower()}.{translit(sm).lower()[:6]}@example.gr",
        "phone": "69" + "".join(str(rng.randint(0, 9)) for _ in range(8)),
    }


def company(rng, valid_afm=True):
    form = rng.choice(FORMS)
    base = f"{rng.choice(WORD1)} {rng.choice(WORD2)}"
    city, zp = rng.choice(CITIES)
    street = f"{rng.choice(STREETS).upper()} {rng.randint(1, 180)}"
    reps = [person(rng) for _ in range(rng.choice([1, 1, 2, 2, 3]))]
    return {
        "legal_name": f"{base} {form[1]}",
        "legal_name_long": f"{base} {form[2]}",
        "legal_name_en": f"{translit(base)} {form[3]}",
        "distinctive_title": base.split()[0],
        "legal_form": form[0],
        "afm": afm(rng, valid_afm),
        "doy": rng.choice(DOY),
        "gemi": "".join(str(rng.randint(0, 9)) for _ in range(9)) + "000",
        "address": f"{street}, {zp}{rng.randint(10, 99)} {city}",
        "address_en": f"{translit(street)}, {zp}{rng.randint(10, 99)} {translit(city)}",
        "registration_date": rand_date(rng, dt.date(1995, 1, 1), dt.date(2024, 12, 31)),
        "capital": f"{rng.choice([4, 10, 25, 50, 100, 250, 500]) * 1000:,}".replace(",", ".") + ",00",
        "representatives": [
            {**p, "role": ROLES[0] if form[0] in ("ΙΚΕ", "ΕΠΕ", "ΟΕ") else rng.choice(ROLES[1:]),
             "from": rand_date(rng, dt.date(2018, 1, 1), dt.date(2026, 6, 30))} for p in reps],
    }


def iban(rng, valid=True):
    """Greek IBAN (27 characters): GR, 2 check digits, 7-digit bank/branch code, 16-digit account.
    Returns (printed in groups of four, normalised without spaces)."""
    bank = rng.choice(["011", "014", "017", "026"]) + "".join(str(rng.randint(0, 9)) for _ in range(4))
    account = "".join(str(rng.randint(0, 9)) for _ in range(16))
    body = "GR00" + bank + account
    check = std_iban.calc_check_digits(body)
    if not valid:
        check = f"{(int(check) + rng.randint(1, 50)) % 97 + 2:02d}"
        if check == std_iban.calc_check_digits(body):
            check = f"{(int(check) + 1) % 97 + 2:02d}"
    number = "GR" + check + bank + account
    printed = " ".join(number[i:i + 4] for i in range(0, len(number), 4))
    return printed, number
