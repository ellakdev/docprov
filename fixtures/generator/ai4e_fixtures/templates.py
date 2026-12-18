# SPDX-License-Identifier: EUPL-1.2
"""The five document types, in Greek and English.

Layouts follow the public field lists only (no real logos, seals or codes):
  tax clearance            AADE decision A.1162/2023 fields; 2 months validity, 1 month with arranged debts
  social-security clearance e-EFKA decision 15435/913/2020 fields; 6 months, 2 months with arranged debts
  GEMI general certificate  public blank templates (forin.gr, ADA BZX6Φ-ΛΛΚ)
  representation certificate public blank templates (same source)
  solemn declaration        paper form of art. 8 law 1599/1986 and the gov.gr digital version
"""
import datetime as dt

from .identities import REFERENCE_DATE, ROLES_EN, translit

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November", "December"]


def add_months(d, n):
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    import calendar
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def fmt_date(d, lang, rng=None):
    if lang == "el" or rng is None or rng.random() < 0.6:
        return d.strftime("%d/%m/%Y")
    return f"{d.day} {MONTHS_EN[d.month - 1]} {d.year}"


def proto(rng, n=7):
    return "".join(str(rng.randint(0, 9)) for _ in range(n))


def hexcode(rng, n=18):
    return "".join(rng.choice("0123456789ABCDEF") for _ in range(n))


def _get(opts, name, value):
    return None if name in opts.get("missing", ()) else value


# ---------------------------------------------------------------------------
def tax_clearance(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    arranged = opts.get("arranged", rng.random() < 0.3)
    until = add_months(issue, 1 if arranged else 2)
    num = f"{proto(rng, 2)}{proto(rng, 6)}/{issue.year}"
    el = lang == "el"
    doc.text("ΕΛΛΗΝΙΚΗ ΔΗΜΟΚΡΑΤΙΑ" if el else "HELLENIC REPUBLIC", bold=True, size=doc.size + 1)
    doc.text("ΑΝΕΞΑΡΤΗΤΗ ΑΡΧΗ ΔΗΜΟΣΙΩΝ ΕΣΟΔΩΝ" if el else "INDEPENDENT AUTHORITY FOR PUBLIC REVENUE")
    doc.text(f"Δ.Ο.Υ. {co['doy']}" if el else f"Tax Office: {translit(co['doy'])}")
    doc.qr_like(num)
    doc.space(1)
    doc.text("ΑΠΟΔΕΙΚΤΙΚΟ ΕΝΗΜΕΡΟΤΗΤΑΣ" if el else "CERTIFICATE OF TAX COMPLIANCE", bold=True,
             size=doc.size + 3, center=True)
    doc.text("(άρθρο 12 ν. 4174/2013)" if el else "(article 12, law 4174/2013)", center=True)
    doc.space(0.8)
    doc.field("Αριθμός" if el else "Certificate no.", "certificate_number", num)
    doc.field("Ημερομηνία έκδοσης" if el else "Date of issue", "issue_date", _get(opts, "issue_date", fmt_date(issue, lang, rng)), issue.isoformat())
    doc.field("Α.Φ.Μ." if el else "Tax ID (AFM)", "afm", _get(opts, "afm", co["afm"]))
    doc.field("Επωνυμία" if el else "Name", "legal_name", _get(opts, "legal_name", co["legal_name"] if el else co["legal_name_en"]),
              co["legal_name"])
    doc.field("Διεύθυνση" if el else "Address", "address", co["address"] if el else co["address_en"])
    purpose = rng.choice(["Είσπραξη χρημάτων από το Δημόσιο", "Κάθε νόμιμη χρήση", "Συμμετοχή σε διαγωνισμό"]) if el else \
        rng.choice(["Collection of payments from public bodies", "Any lawful use", "Participation in a public tender"])
    doc.field("Σκοπός" if el else "Purpose", "purpose", purpose)
    doc.space(0.6)
    if arranged:
        doc.paragraph("Ο ανωτέρω έχει υπαχθεί σε ρύθμιση οφειλών και είναι ενήμερος ως προς την καταβολή των δόσεων." if el else
                      "The above taxpayer has arranged debts in instalments and is up to date with payments.")
    else:
        doc.paragraph("Βεβαιώνεται ότι ο ανωτέρω φορολογούμενος δεν έχει ληξιπρόθεσμες οφειλές προς τη Φορολογική Διοίκηση." if el else
                      "It is certified that the above taxpayer has no overdue debts to the Tax Administration.")
    doc.space(0.5)
    doc.field("Ισχύει έως" if el else "Valid until", "valid_until", _get(opts, "valid_until", fmt_date(until, lang, rng)), until.isoformat(), bold_value=True)
    doc.field("Κωδικός επαλήθευσης" if el else "Verification code", "verification_code", hexcode(rng, 16))
    doc.stamp(["ΣΥΝΘΕΤΙΚΗ", "ΣΦΡΑΓΙΔΑ", "TEST"])
    return {"issue_date": issue, "valid_until": until, "arranged_debts": arranged,
            "validity_rule": "valid_until printed; 2 months, 1 month with arranged debts"}


def social_security_clearance(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    arranged = opts.get("arranged", rng.random() < 0.25)
    until = add_months(issue, 2 if arranged else 6)
    el = lang == "el"
    doc.text(f"Ημερομηνία: {fmt_date(issue, 'el')}" if el else f"Date: {fmt_date(issue, 'en', rng)}", x=doc.right - 170)
    doc.text(f"Αριθμ. Πρωτ: {proto(rng)}" if el else f"Ref. no.: {proto(rng)}", x=doc.right - 170)
    code = hexcode(rng, 18)
    doc.space(0.3)
    doc.text("ΗΛΕΚΤΡΟΝΙΚΟΣ ΕΘΝΙΚΟΣ ΦΟΡΕΑΣ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ (e-Ε.Φ.Κ.Α.)" if el else
             "e-EFKA — ELECTRONIC NATIONAL SOCIAL SECURITY FUND", bold=True)
    doc.space(1)
    doc.text("ΑΠΟΔΕΙΚΤΙΚΟ ΑΣΦΑΛΙΣΤΙΚΗΣ ΕΝΗΜΕΡΟΤΗΤΑΣ" if el else "CERTIFICATE OF SOCIAL SECURITY COMPLIANCE",
             bold=True, size=doc.size + 3, center=True)
    doc.space(0.6)
    doc.field("Κωδικός εγκυρότητας" if el else "Validity code", "validity_code", code)
    doc.field("Ημερομηνία έκδοσης" if el else "Date of issue", "issue_date", _get(opts, "issue_date", fmt_date(issue, lang, rng)), issue.isoformat())
    doc.field("Επωνυμία εργοδότη" if el else "Employer name", "legal_name", _get(opts, "legal_name", co["legal_name"] if el else co["legal_name_en"]), co["legal_name"])
    doc.field("Α.Φ.Μ." if el else "Tax ID (AFM)", "afm", _get(opts, "afm", co["afm"]))
    ame = proto(rng, 10)
    doc.field("Α.Μ.Ε." if el else "Employer reg. no. (AME)", "employer_registry_number", ame)
    doc.field("Διεύθυνση" if el else "Address", "address", co["address"] if el else co["address_en"])
    purpose = rng.choice(["Είσπραξη από Δημόσιο", "Κάθε νόμιμη χρήση", "Συμμετοχή σε διαγωνισμό"]) if el else \
        rng.choice(["Collection from public bodies", "Any lawful use", "Participation in a public tender"])
    doc.field("Αιτιολογία" if el else "Purpose", "purpose", purpose)
    doc.space(0.5)
    doc.paragraph(("Ο ανωτέρω εργοδότης είναι ασφαλιστικά ενήμερος, με ρύθμιση οφειλών." if arranged else
                   "Ο ανωτέρω εργοδότης είναι ασφαλιστικά ενήμερος.") if el else
                  ("The above employer is up to date, with arranged debts." if arranged else
                   "The above employer is up to date with social security contributions."))
    doc.field("Ισχύει μέχρι" if el else "Valid until", "valid_until", _get(opts, "valid_until", fmt_date(until, lang, rng)), until.isoformat(), bold_value=True)
    doc.stamp(["ΣΥΝΘΕΤΙΚΗ", "ΣΦΡΑΓΙΔΑ", "TEST"])
    return {"issue_date": issue, "valid_until": until, "arranged_debts": arranged,
            "validity_rule": "valid_until printed; 6 months, 2 months with arranged debts"}


def _gemi_header(doc, el):
    doc.text("ΕΛΛΗΝΙΚΗ ΔΗΜΟΚΡΑΤΙΑ" if el else "HELLENIC REPUBLIC", bold=True)
    doc.text("ΓΕΝΙΚΟ ΕΜΠΟΡΙΚΟ ΜΗΤΡΩΟ (Γ.Ε.ΜΗ.)" if el else "GENERAL COMMERCIAL REGISTRY (G.E.MI.)")
    doc.text("ΥΠΗΡΕΣΙΑ ΓΕΜΗ — ΣΥΝΘΕΤΙΚΟ ΕΠΙΜΕΛΗΤΗΡΙΟ" if el else "GEMI OFFICE — SYNTHETIC CHAMBER")


def gemi_general_certificate(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    el = lang == "el"
    _gemi_header(doc, el)
    pr = f"{proto(rng)}.{proto(rng)}"
    doc.qr_like(pr)
    doc.space(1)
    doc.text("ΓΕΝΙΚΟ ΠΙΣΤΟΠΟΙΗΤΙΚΟ" if el else "GENERAL CERTIFICATE", bold=True, size=doc.size + 3, center=True)
    doc.space(0.5)
    doc.field("Αρ. πρωτοκόλλου" if el else "Protocol no.", "protocol_number", pr)
    doc.field("Ημερομηνία" if el else "Date", "issue_date", _get(opts, "issue_date", fmt_date(issue, lang, rng)), issue.isoformat())
    doc.paragraph("Πιστοποιείται ότι στο Γενικό Εμπορικό Μητρώο είναι καταχωρισμένη η εταιρεία με τα κατωτέρω στοιχεία:" if el else
                  "It is certified that the company below is registered in the General Commercial Registry:")
    doc.space(0.3)
    doc.field("Αριθμός Γ.Ε.ΜΗ." if el else "GEMI no.", "gemi_number", _get(opts, "gemi_number", co["gemi"]))
    doc.field("Επωνυμία" if el else "Name", "legal_name", _get(opts, "legal_name", co["legal_name_long"] if el else co["legal_name_en"]), co["legal_name"])
    doc.field("Διακριτικός τίτλος" if el else "Distinctive title", "distinctive_title", co["distinctive_title"] if el else translit(co["distinctive_title"]))
    doc.field("Νομική μορφή" if el else "Legal form", "legal_form", co["legal_form"] if el else translit(co["legal_form"]))
    doc.field("Α.Φ.Μ." if el else "Tax ID (AFM)", "afm", _get(opts, "afm", co["afm"]))
    doc.field("Έδρα" if el else "Registered seat", "address", co["address"] if el else co["address_en"])
    doc.field("Ημ/νία σύστασης" if el else "Date of incorporation", "registration_date",
              fmt_date(co["registration_date"], lang, rng), co["registration_date"].isoformat())
    doc.field("Κεφάλαιο (€)" if el else "Capital (EUR)", "capital", co["capital"])
    status = opts.get("status", "Ενεργή" if el else "Active")
    doc.field("Κατάσταση" if el else "Status", "status", status, "active" if status in ("Ενεργή", "Active") else "inactive")
    doc.space(0.4)
    doc.paragraph("Το παρόν εκδίδεται ύστερα από αίτηση του ενδιαφερομένου για κάθε νόμιμη χρήση." if el else
                  "This certificate is issued at the request of the interested party for any lawful use.")
    doc.stamp(["ΣΥΝΘΕΤΙΚΗ", "ΥΠΗΡΕΣΙΑ ΓΕΜΗ", "TEST"])
    return {"issue_date": issue, "valid_until": None,
            "validity_rule": "no expiry printed; tender rule: issued within 30 days before submission"}


def representation_certificate(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    el = lang == "el"
    _gemi_header(doc, el)
    pr = f"{proto(rng)}.{proto(rng)}"
    doc.qr_like(pr)
    doc.space(1)
    doc.text("ΠΙΣΤΟΠΟΙΗΤΙΚΟ ΕΚΠΡΟΣΩΠΗΣΗΣ" if el else "CERTIFICATE OF REPRESENTATION", bold=True, size=doc.size + 3, center=True)
    doc.space(0.5)
    doc.field("Αρ. πρωτοκόλλου" if el else "Protocol no.", "protocol_number", pr)
    doc.field("Ημερομηνία" if el else "Date", "issue_date", _get(opts, "issue_date", fmt_date(issue, lang, rng)), issue.isoformat())
    doc.field("Αριθμός Γ.Ε.ΜΗ." if el else "GEMI no.", "gemi_number", _get(opts, "gemi_number", co["gemi"]))
    doc.field("Επωνυμία" if el else "Name", "legal_name", _get(opts, "legal_name", co["legal_name_long"] if el else co["legal_name_en"]), co["legal_name"])
    doc.field("Α.Φ.Μ." if el else "Tax ID (AFM)", "afm", _get(opts, "afm", co["afm"]))
    doc.space(0.5)
    doc.paragraph("Πιστοποιείται ότι, σύμφωνα με τα στοιχεία του Γ.Ε.ΜΗ., η εταιρεία εκπροσωπείται από τα κατωτέρω πρόσωπα:" if el else
                  "It is certified that, according to GEMI records, the company is represented by the persons below:")
    doc.space(0.3)
    for i, r in enumerate(co["representatives"]):
        name = f"{r['surname']} {r['first_name']}" if el else f"{translit(r['surname']).upper()} {translit(r['first_name']).upper()}"
        doc.field("Ονοματεπώνυμο" if el else "Full name", f"representatives[{i}].name", name,
                  f"{r['first_name']} {r['surname']}", pii="name")
        doc.field("Ιδιότητα" if el else "Capacity", f"representatives[{i}].role", r["role"] if el else ROLES_EN[r["role"]], r["role"])
        doc.field("Α.Φ.Μ. προσώπου" if el else "Personal tax ID", f"representatives[{i}].afm", r["afm"], pii="tax_id")
        doc.field("Από" if el else "Since", f"representatives[{i}].from", fmt_date(r["from"], lang, rng), r["from"].isoformat())
        doc.space(0.3)
    doc.paragraph("Η εταιρεία δεσμεύεται με μόνη την υπογραφή του εκπροσώπου." if el else
                  "The company is bound by the sole signature of the representative.")
    doc.stamp(["ΣΥΝΘΕΤΙΚΗ", "ΥΠΗΡΕΣΙΑ ΓΕΜΗ", "TEST"])
    return {"issue_date": issue, "valid_until": None,
            "validity_rule": "no expiry printed; tender rule: issued within 30 days before submission"}


def solemn_declaration(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    el = lang == "el"
    p = co["representatives"][0]
    tr = (lambda s: s) if el else (lambda s: translit(s).upper())
    code = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz0123456789_-") for _ in range(22))
    if opts.get("digital", True):
        doc.text(f"Κωδικός: {code}" if el else f"Code: {code}", size=doc.size - 1)
    doc.text("ΥΠΕΥΘΥΝΗ ΔΗΛΩΣΗ" if el else "SOLEMN DECLARATION", bold=True, size=doc.size + 4, center=True)
    doc.text("(άρθρο 8 Ν.1599/1986)" if el else "(article 8, law 1599/1986)", center=True)
    doc.space(0.5)
    doc.paragraph("Η ακρίβεια των στοιχείων που υποβάλλονται με αυτή τη δήλωση μπορεί να ελεγχθεί με βάση το αρχείο άλλων υπηρεσιών." if el else
                  "The accuracy of the data in this declaration may be checked against the records of other services.",
                  size=doc.size - 1)
    doc.space(0.4)
    recipient = opts.get("recipient", rng.choice(["ΕΔΥΤΕ Α.Ε.", "ΕΕΛΛΑΚ", "Αναθέτουσα Αρχή", "Κάθε αρμόδια αρχή"]))
    doc.field("ΠΡΟΣ" if el else "TO", "recipient", recipient if el else translit(recipient).upper())
    doc.field("Όνομα" if el else "First name", "declarant.first_name", _get(opts, "declarant.first_name", tr(p["first_name"])), p["first_name"], pii="name")
    doc.field("Επώνυμο" if el else "Surname", "declarant.surname", tr(p["surname"]), p["surname"], pii="name")
    doc.field("Όνομα πατέρα" if el else "Father's name", "declarant.father_name", tr(p["father_name"]), p["father_name"], pii="family")
    doc.field("Όνομα μητέρας" if el else "Mother's name", "declarant.mother_name", tr(p["mother_name"]), p["mother_name"], pii="family")
    doc.field("Ημερομηνία γέννησης" if el else "Date of birth", "declarant.birth_date", fmt_date(p["birth_date"], lang, rng), p["birth_date"].isoformat(), pii="birth_date")
    doc.field("Τόπος γέννησης" if el else "Place of birth", "declarant.birth_place", tr(p["birth_place"]), p["birth_place"], pii="birth_place")
    doc.field("Αριθμός Δελτίου Ταυτότητας" if el else "ID card number", "declarant.id_card", _get(opts, "declarant.id_card", p["id_card"]), p["id_card"].replace(" ", ""), pii="id_number")
    doc.field("Α.Φ.Μ." if el else "Tax ID (AFM)", "declarant.afm", p["afm"], pii="tax_id")
    doc.field("Α.Μ.Κ.Α." if el else "Social security no. (AMKA)", "declarant.amka", p["amka"], pii="social_security_number")
    doc.field("Διεύθυνση κατοικίας" if el else "Home address", "declarant.address", tr(p["address"]), p["address"], pii="address")
    doc.field("E-mail", "declarant.email", p["email"], pii="email")
    if opts.get("iban"):
        printed, normalized = opts["iban"]
        f = doc.field("IBAN λογαριασμού" if el else "Bank account (IBAN)", "declarant.iban", printed, normalized,
                      pii="financial_account")
        if f is not None and opts.get("iban_invalid"):
            f["deliberately_invalid"] = True
    doc.space(0.5)
    role = p["role"]
    body = (f"Με ατομική μου ευθύνη και γνωρίζοντας τις κυρώσεις που προβλέπονται από τις διατάξεις της παρ. 6 του άρθρου 22 του Ν. 1599/1986, "
            f"δηλώνω ότι, ως {role} της εταιρείας «{co['legal_name']}» με Α.Φ.Μ. {co['afm']}, "
            + rng.choice([
                "η εταιρεία δεν τελεί υπό πτώχευση, εκκαθάριση ή αναγκαστική διαχείριση.",
                "αποδέχομαι πλήρως και ανεπιφυλάκτως τους όρους της διακήρυξης.",
                "δεν συντρέχουν στο πρόσωπό μου λόγοι αποκλεισμού από διαδικασίες σύναψης δημοσίων συμβάσεων.",
                "η εταιρεία δεν έχει αθετήσει τις υποχρεώσεις της ως προς την καταβολή φόρων και εισφορών κοινωνικής ασφάλισης.",
                "τα στοιχεία του φακέλου είναι αληθή και ακριβή."])) if el else (
        f"Under my personal responsibility and aware of the penalties under article 22(6) of law 1599/1986, I declare that, "
        f"as {ROLES_EN[role]} of «{co['legal_name_en']}» with tax ID {co['afm']}, "
        + rng.choice(["the company is not bankrupt, in liquidation or under compulsory administration.",
                      "I fully and unreservedly accept the terms of the call for tenders.",
                      "no grounds for exclusion from public procurement apply to me.",
                      "the company has met its obligations to pay taxes and social security contributions.",
                      "the information in the file is true and accurate."]))
    doc.paragraph(body, name="declaration_text")
    doc.space(0.8)
    doc.field("Ημερομηνία" if el else "Date", "declaration_date", _get(opts, "declaration_date", fmt_date(issue, lang, rng)), issue.isoformat())
    doc.text("Ο/Η Δηλών/ούσα" if el else "The declarant", x=doc.right - 150)
    doc.text(f"{tr(p['first_name'])} {tr(p['surname'])}", x=doc.right - 150, gap=doc.size * 2)
    if opts.get("digital", True):
        doc.paragraph("Το έγγραφο υπογράφηκε ηλεκτρονικά μέσω της υπηρεσίας έκδοσης εγγράφων (συνθετικό)." if el else
                      "This document was signed electronically through the document issuance service (synthetic).", size=doc.size - 1.5)
    return {"issue_date": issue, "valid_until": None, "declarant_is_representative": True,
            "validity_rule": "no expiry; tender rule: dated after the call and before submission"}


TYPES = {
    "tax_clearance_certificate": tax_clearance,
    "social_security_clearance_certificate": social_security_clearance,
    "gemi_general_certificate": gemi_general_certificate,
    "representation_certificate": representation_certificate,
    "solemn_declaration": solemn_declaration,
}


def validity_status(doc_type, info, ref=REFERENCE_DATE):
    if info.get("valid_until"):
        return "valid" if info["valid_until"] >= ref else "expired"
    if doc_type in ("gemi_general_certificate", "representation_certificate"):
        return "valid" if (ref - info["issue_date"]).days <= 30 else "stale"
    return "not_applicable"
