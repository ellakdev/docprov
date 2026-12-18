# SPDX-License-Identifier: EUPL-1.2
"""Realism layout variants of the five document types.

They follow the label wording and page structure of issued certificates (labels and layout only; no document,
image or value of an issued certificate is stored or reproduced). Every value is invented by identities.py.
The original layouts in templates.py stay as they are; these are extra variants under realism/.

  tax clearance            top-right protocol box, taxpayer block, two-column validity (from/until), purpose
                           sentence, expiry date in words, requester block (a natural person) as a variant
  social-security          uppercase labels with " : ", blank employer registry number as a variant,
                           valid-until only inside the validity sentence
  GEMI general certificate signature appearance box over the header, EUID, three pages with a registry table
                           (dates, wrapped subjects, codes); an English certified translation with a translator header
  representation           representatives as a table (name | father | AFM | role | representation | term),
                           surname-first names over two lines
  solemn declaration       form grid with row-mates, parents' full names, phone; AMKA as a variant
"""
import datetime as dt
import re
import unicodedata

from reportlab.pdfbase import pdfmetrics

from . import identities as ids
from .templates import add_months, hexcode, proto

MONTHS_GEN = ["ΙΑΝΟΥΑΡΙΟΥ", "ΦΕΒΡΟΥΑΡΙΟΥ", "ΜΑΡΤΙΟΥ", "ΑΠΡΙΛΙΟΥ", "ΜΑΙΟΥ", "ΙΟΥΝΙΟΥ", "ΙΟΥΛΙΟΥ", "ΑΥΓΟΥΣΤΟΥ",
              "ΣΕΠΤΕΜΒΡΙΟΥ", "ΟΚΤΩΒΡΙΟΥ", "ΝΟΕΜΒΡΙΟΥ", "ΔΕΚΕΜΒΡΙΟΥ"]
UNITS = ["", "ΕΝΑ", "ΔΥΟ", "ΤΡΙΑ", "ΤΕΣΣΕΡΑ", "ΠΕΝΤΕ", "ΕΞΙ", "ΕΠΤΑ", "ΟΚΤΩ", "ΕΝΝΕΑ", "ΔΕΚΑ", "ΕΝΤΕΚΑ", "ΔΩΔΕΚΑ",
         "ΔΕΚΑΤΡΙΑ", "ΔΕΚΑΤΕΣΣΕΡΑ", "ΔΕΚΑΠΕΝΤΕ", "ΔΕΚΑΕΞΙ", "ΔΕΚΑΕΠΤΑ", "ΔΕΚΑΟΚΤΩ", "ΔΕΚΑΕΝΝΕΑ"]
TENS = {2: "ΕΙΚΟΣΙ", 3: "ΤΡΙΑΝΤΑ"}


def number_words(n):
    if n < 20:
        return UNITS[n]
    return (TENS[n // 10] + (" " + UNITS[n % 10] if n % 10 else "")).strip()


def date_words(d):
    """15/01/2027 -> 'ΔΕΚΑΠΕΝΤΕ ΙΑΝΟΥΑΡΙΟΥ ΔΥΟ ΧΙΛΙΑΔΕΣ ΕΙΚΟΣΙ ΕΠΤΑ'."""
    return f"{number_words(d.day)} {MONTHS_GEN[d.month - 1]} ΔΥΟ ΧΙΛΙΑΔΕΣ {number_words(d.year - 2000)}".strip()


def caps(s):
    """Uppercase without accents, as printed on the certificates."""
    s = unicodedata.normalize("NFD", s.upper())
    return unicodedata.normalize("NFC", "".join(ch for ch in s if unicodedata.category(ch) != "Mn"))


def dmy(d):
    return d.strftime("%d/%m/%Y")


# -- drawing helpers on top of render.Doc -------------------------------------
def put(doc, x, s, *, y=None, size=None, bold=False, name=None, normalized=None, pii=None):
    """Draw `s` at (x, y) without moving the cursor; record it as field `name` if given. Returns (box, x_end)."""
    size = size or doc.size
    font = doc.bold if bold else doc.font
    y = doc.y if y is None else y
    doc.c.setFont(font, size)
    doc.c.drawString(x, y, s)
    box = doc._box(x, y, s, font, size)
    if name:
        doc.record(name, s, normalized if normalized is not None else s, box, pii=pii)
    return box, x + pdfmetrics.stringWidth(s, font, size)


def labelled(doc, x, label, value, *, y=None, size=None, name=None, normalized=None, pii=None, bold_value=False,
             max_x=None, gap=4):
    """`label` then `value` on one line, starting at x. The value shrinks to end before max_x."""
    size = size or doc.size
    _, xe = put(doc, x, label, y=y, size=size)
    vx = xe + gap
    vsize = size
    font = doc.bold if bold_value else doc.font
    limit = (max_x or doc.right) - vx
    while pdfmetrics.stringWidth(value, font, vsize) > limit and vsize > 6:
        vsize -= 0.5
    return put(doc, vx, value, y=y, size=vsize, bold=bold_value, name=name, normalized=normalized, pii=pii)


def wrap(text, width, font, size):
    lines, line = [], ""
    for w in text.split():
        t = (line + " " + w).strip()
        if line and pdfmetrics.stringWidth(t, font, size) > width:
            lines.append(line)
            line = w
        else:
            line = t
    if line:
        lines.append(line)
    return lines


def lines_at(doc, x, lines, *, y=None, size=None, lead=None, name=None, normalized=None, pii=None):
    """Draw several lines downwards from (x, y); record one union box. Returns the number of lines."""
    size = size or doc.size
    lead = lead or size * 1.3
    y = doc.y if y is None else y
    boxes = []
    for k, ln in enumerate(lines):
        b, _ = put(doc, x, ln, y=y - k * lead, size=size)
        boxes.append(b)
    if name and boxes:
        union = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
        doc.record(name, " ".join(lines), normalized if normalized is not None else " ".join(lines), union, pii=pii)
    return len(lines)


def hline(doc, y, x0=None, x1=None, width=0.5):
    doc.c.setLineWidth(width)
    doc.c.line(x0 if x0 is not None else doc.left, y, x1 if x1 is not None else doc.right, y)


def split_address(address):
    """'ΣΤΑΔΙΟΥ 12, 10512 ΑΘΗΝΑ' -> ('ΣΤΑΔΙΟΥ', '12', '10512', 'ΑΘΗΝΑ')."""
    m = re.match(r"^(.*?)\s+(\d+),\s*(\d{5})\s+(.*)$", address)
    return m.groups() if m else (address, "", "", "")


# -- tax clearance -------------------------------------------------------------
TAX_PURPOSES = [
    "Το παρόν χορηγείται για είσπραξη χρημάτων από φορείς του Δημοσίου τομέα (πλην Κεντρικής Διοίκησης) "
    "και ισχύει για 1 μήνα.",
    "ΤΟ ΠΑΡΟΝ ΧΟΡΗΓΕΙΤΑΙ ΓΙΑ ΚΑΘΕ ΝΟΜΙΜΗ ΧΡΗΣΗ (ΕΚΤΟΣ ΕΙΣΠΡΑΞΗΣ ΧΡΗΜΑΤΩΝ ΚΑΙ ΜΕΤΑΒΙΒΑΣΗΣ ΑΚΙΝΗΤΩΝ) "
    "ΚΑΙ ΙΣΧΥΕΙ ΓΙΑ 1 ΜΗΝΑ.",
]


def tax_clearance(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    until = add_months(issue, 1)
    s = doc.size
    y0 = doc.y
    bx = doc.right - 290
    num = proto(rng, 9)
    hh, mm, ss = rng.randint(8, 20), rng.randint(0, 59), rng.randint(0, 59)
    doc.c.setLineWidth(0.6)
    doc.c.rect(bx - 6, y0 - 2.6 * s * 1.5, 222, 3.5 * s * 1.5)
    labelled(doc, bx, "Αριθμός Πρωτοκόλλου:", num, y=y0 + s * 0.2, size=s - 1.5, name="certificate_number")
    _, xe = labelled(doc, bx, "Ημερομηνία, Ώρα έκδοσης:", dmy(issue), y=y0 - s * 1.3, size=s - 1.5, name="issue_date",
                     normalized=issue.isoformat())
    put(doc, xe + 4, f"{hh:02d}:{mm:02d}:{ss:02d}", y=y0 - s * 1.3, size=s - 1.5)
    doc.text("ΕΛΛΗΝΙΚΗ ΔΗΜΟΚΡΑΤΙΑ", bold=True, size=s - 1)
    doc.text("Α.Α.Δ.Ε.", size=s - 1.5)
    doc.y = min(doc.y, y0 - 3 * s * 1.5)
    doc.space(1)
    doc.text("ΑΠΟΔΕΙΚΤΙΚΟ ΕΝΗΜΕΡΟΤΗΤΑΣ ΓΙΑ ΧΡΕΗ ΠΡΟΣ ΤΟ ΔΗΜΟΣΙΟ", bold=True, size=s + 2, center=True)
    doc.space(0.8)
    doc.text("ΣΤΟΙΧΕΙΑ ΦΟΡΟΛΟΓΟΥΜΕΝΟΥ", bold=True)
    hline(doc, doc.y + s * 1.1)
    mid = doc.left + 190
    labelled(doc, doc.left, "ΑΦΜ:", co["afm"], name="afm", max_x=mid - 10)
    code = f"({rng.randint(1101, 9999)})"
    _, xe = labelled(doc, mid, "ΔΟΥ:", code)
    put(doc, xe + 4, co["doy"], name="tax_office")
    doc.space(1)
    printed = re.sub(r"\s+", " ", co["legal_name"].replace(".", " ")).strip()
    labelled(doc, doc.left, "ΕΠΩΝΥΜΙΑ:", printed, name="legal_name", normalized=co["legal_name"])
    doc.space(1)
    street, no, zp, city = split_address(co["address"])
    labelled(doc, doc.left, "ΔΙΕΥΘΥΝΣΗ:", f"{street} {no} - {zp} - {city}", name="address", normalized=co["address"])
    doc.space(1.4)
    doc.paragraph("ΒΕΒΑΙΩΝΕΤΑΙ ΟΤΙ Ο ΠΑΡΑΠΑΝΩ ΕΙΝΑΙ ΕΝΗΜΕΡΟΣ ΓΙΑ ΤΑ ΧΡΕΗ ΤΟΥ ΣΤΗ ΦΟΡΟΛΟΓΙΚΗ ΔΙΟΙΚΗΣΗ")
    doc.space(0.6)
    col2 = doc.left + 220
    put(doc, doc.left, "Ισχύει από", bold=True)
    put(doc, col2, "Ισχύει έως", bold=True)
    doc.space(1)
    put(doc, doc.left, dmy(issue), name="valid_from", normalized=issue.isoformat())
    put(doc, col2, dmy(until), name="valid_until", normalized=until.isoformat())
    doc.space(1.5)
    purpose = TAX_PURPOSES[opts.get("purpose", rng.randrange(len(TAX_PURPOSES)))]
    doc.paragraph(purpose, name="purpose")
    doc.space(0.6)
    labelled(doc, doc.left, "Ημερομηνία λήξης ισχύος:", date_words(until), name="valid_until_words",
             normalized=until.isoformat(), bold_value=True)
    doc.space(1.6)
    if opts.get("requester"):
        p = ids.person(rng)
        doc.paragraph("Η ΠΑΡΟΥΣΑ ΧΟΡΗΓΕΙΤΑΙ ΑΠΟΚΛΕΙΣΤΙΚΑ ΓΙΑ ΧΡΗΣΗ ΑΠΟ ΤΟΝ ΑΙΤΟΥΝΤΑ")
        doc.space(0.3)
        lx = doc.left + 110
        for label, name, value, norm, pii in [
            ("ΕΠΩΝΥΜΟ:", "requester.surname", caps(p["surname"]), p["surname"], "name"),
            ("ΟΝΟΜΑ:", "requester.first_name", caps(p["first_name"]), p["first_name"], "name"),
            ("ΠΑΤΡΩΝΥΜΟ:", "requester.father_name", caps(p["father_name"]), p["father_name"], "family"),
            ("ΔΙΕΥΘΥΝΣΗ:", "requester.address", caps(p["address"]), p["address"], "address"),
        ]:
            put(doc, doc.left, label)
            put(doc, lx, value, name=name, normalized=norm, pii=pii)
            doc.space(1)
    # page footer of the issuer
    created = f"{dmy(issue)} {hh:02d}:{mm:02d}:{(ss + 1) % 60:02d} +02:00"
    put(doc, doc.left, f"Ημ/νία δημιουργίας: {created}", y=62, size=s - 2)
    put(doc, doc.left, "Η εγκυρότητα ελέγχεται ψηφιακά", y=52, size=s - 2)
    put(doc, doc.W / 2 - 6, "1/1", y=52, size=s - 2)
    doc.qr_like(num)
    return {"issue_date": issue, "valid_until": until, "arranged_debts": False,
            "validity_rule": "valid_until printed as 'Ισχύει έως' and in words; 1 month"}


# -- social-security clearance --------------------------------------------------
SSC_PURPOSES = [
    "Για την είσπραξη απαιτήσεων από φορείς του Δημοσίου, με παρακράτηση ποσού {amount} €",
    "Για κάθε νόμιμη χρήση, προβλεπόμενη από ειδικές διατάξεις, πέραν αυτών του Ν. 4611/2019",
]
FORM_LONG = {"ΑΕ": "ΑΝΩΝΥΜΗ ΕΤΑΙΡΕΙΑ", "ΙΚΕ": "ΙΔΙΩΤΙΚΗ ΚΕΦΑΛΑΙΟΥΧΙΚΗ ΕΤΑΙΡΕΙΑ",
             "ΕΠΕ": "ΕΤΑΙΡΕΙΑ ΠΕΡΙΟΡΙΣΜΕΝΗΣ ΕΥΘΥΝΗΣ", "ΟΕ": "ΟΜΟΡΡΥΘΜΗ ΕΤΑΙΡΕΙΑ"}


def social_security_clearance(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    until = add_months(issue, 6)
    s = doc.size
    bx = doc.right - 215
    y0 = doc.y
    rows = [("Ημερομηνία:", dmy(issue), "issue_date", issue.isoformat()),
            ("Αριθμ. Συστήματος:", f"000/Φ/{proto(rng, 8)}/{issue.year}", None, None),
            ("Αριθμ. Πρωτ:", proto(rng, 7), None, None),
            ("Ώρα:", f"{rng.randint(8, 20):02d}:{rng.randint(0, 59):02d}", None, None),
            ("Αριθμός Εγκυρότητας:", hexcode(rng, 18), "validity_code", None)]
    for k, (label, value, name, norm) in enumerate(rows):
        labelled(doc, bx, label, value, y=y0 - k * s * 1.35, size=s - 1, name=name, normalized=norm)
    doc.y = y0 - len(rows) * s * 1.35
    doc.space(1)
    doc.text("ΑΠΟΔΕΙΚΤΙΚΟ ΑΣΦΑΛΙΣΤΙΚΗΣ ΕΝΗΜΕΡΟΤΗΤΑΣ (Ν.4611/2019)", bold=True, size=s + 2, center=True)
    doc.space(0.8)
    doc.text("Ο e-Ε.Φ.Κ.Α βεβαιώνει ότι Ο/Η:")
    doc.space(0.3)
    vx = doc.left + 185
    ame = None if opts.get("ame_blank") else proto(rng, 10)
    for label, name, value, norm in [
        ("ΟΝΟΜΑΤΕΠΩΝΥΜΟ/ΕΠΩΝΥΜΙΑ :", "legal_name", co["legal_name"], co["legal_name"]),
        ("Α.Μ.Ε./Α.Μ.Α. :", "employer_registry_number", ame, ame),
        ("Α.Φ.Μ. :", "afm", co["afm"], co["afm"]),
        ("ΕΙΔΟΣ ΕΠΙΧΕΙΡΗΣΗΣ :", "business_type", FORM_LONG.get(co["legal_form"], co["legal_form"]), None),
        ("Δ/ΝΣΗ ΕΠΙΧΕΙΡΗΣΗΣ :", "address", co["address"], co["address"]),
    ]:
        put(doc, doc.left, label, size=s - 0.5)
        if value:
            size = s
            while pdfmetrics.stringWidth(value, doc.font, size) > doc.right - vx and size > 6:
                size -= 0.5
            put(doc, vx, value, size=size, name=name, normalized=norm)
        doc.space(1)
    doc.space(0.4)
    doc.paragraph("* Δεν οφείλει ληξιπρόθεσμες ασφαλιστικές εισφορές για το προσωπικό του/της.")
    doc.space(0.4)
    doc.paragraph("Η βεβαίωση εκδίδεται σύμφωνα με τις διατάξεις του Ν.4611/2019, της ΥΑ 15435/913/16.04.2020 και της "
                  "ΚΥΑ οικ.17535/Δ1.6002/6.5.2020, όπως ισχύουν.", size=s - 1)
    doc.space(0.4)
    doc.text("Η βεβαίωση αυτή ισχύει αποκλειστικά:")
    purpose = SSC_PURPOSES[rng.randrange(len(SSC_PURPOSES))].format(amount=f"{rng.randint(100, 9000)},{rng.randint(10, 99)}")
    doc.paragraph("- " + purpose)
    doc.space(0.6)
    prefix = "ΙΣΧΥΕΙ ΕΠΙ ΕΞΙ (6) ΜΗΝΕΣ ΑΠΟ ΤΗΝ ΕΚΔΟΣΗ ΤΗΣ (Μέχρι"
    _, xe = put(doc, doc.left, prefix, bold=True)
    _, xe = put(doc, xe + s * 0.3, dmy(until), bold=True, name="valid_until", normalized=until.isoformat())
    put(doc, xe + s * 0.4, ")", bold=True)
    doc.space(1.5)
    doc.paragraph("Η βεβαίωση εκδίδεται με την επιφύλαξη ελέγχου και δεν αποτελεί απόδειξη εξόφλησης οφειλών "
                  "που ενδεχομένως προκύψουν.", size=s - 1)
    doc.space(1.2)
    official = ids.person(rng)
    doc.text("Ο/Η Προϊστάμενος/η του Τμήματος", x=doc.right - 200)
    doc.text(f"{official['first_name']} {official['surname']}", x=doc.right - 200)
    return {"issue_date": issue, "valid_until": until, "arranged_debts": False,
            "validity_rule": "valid_until only inside the validity sentence; 6 months"}


# -- GEMI certificates --------------------------------------------------------------
SUBJECTS = [
    "Καταχώριση οικονομικών καταστάσεων χρήσης {year}",
    "Τροποποίηση καταστατικού ως προς την έδρα και τον σκοπό της εταιρείας",
    "Ανακοίνωση εκλογής νέου Διοικητικού Συμβουλίου και συγκρότησης σε σώμα",
    "Πρόσκληση τακτικής γενικής συνέλευσης",
    "Αύξηση εταιρικού κεφαλαίου και τροποποίηση του σχετικού άρθρου του καταστατικού",
    "Ορισμός διαχειριστή",
    "Μεταβολή στοιχείων επικοινωνίας",
    "Καταχώριση πρακτικού γενικής συνέλευσης για έγκριση οικονομικών καταστάσεων και απαλλαγή διοίκησης",
    "Έναρξη εργασιών",
]
SUBJECTS_EN = [
    "Registration of the financial statements for {year}",
    "Amendment of the articles of association regarding the registered seat and the objects",
    "Announcement of the election of a new Board of Directors",
    "Appointment of an administrator",
    "Change of contact details",
]


def _issuer(doc, rng, el, with_department=False):
    s = doc.size
    lines = ["ΣΥΝΘΕΤΙΚΟ ΕΠΙΜΕΛΗΤΗΡΙΟ ΔΟΚΙΜΩΝ", "Αρμόδια Υπηρεσία Γ.Ε.ΜΗ."] if el else \
        ["SYNTHETIC CHAMBER OF COMMERCE (TEST)", "Competent G.E.MI. Office"]
    street = f"{rng.choice(ids.STREETS)} {rng.randint(1, 99)}"
    clerk = ids.person(rng)
    lines += [f"Ταχ.Δ/νση: {street}" if el else f"Address: {ids.translit(street)}",
              f"Τ.Κ.: {rng.choice(ids.CITIES)[1]}{rng.randint(10, 99)}" if el else f"Postcode: 105{rng.randint(10, 99)}",
              f"Πληροφορίες: {clerk['first_name']} {clerk['surname']}" if el else
              f"Information: {ids.translit(clerk['first_name'])} {ids.translit(clerk['surname'])}",
              f"Τηλέφωνο: 210{rng.randint(1000000, 9999999)}" if el else f"Telephone: 210{rng.randint(1000000, 9999999)}",
              "E-mail: gemi@example.gr"]
    if with_department:
        lines += ["Διεύθυνση: Μητρώου", "Τμήμα: Καταχωρίσεων"] if el else ["Directorate: Registry", "Department: Entries"]
    for ln in lines:
        doc.text(ln, size=s - 1.5, gap=(s - 1.5) * 1.4)


def _signature_box(doc, rng, issue):
    """Signature appearance box drawn over the header (overlaps it in reading order)."""
    s = doc.size - 2.5
    x0 = doc.left + 150
    ytop = doc.H - 30
    doc.c.saveState()
    doc.c.setStrokeColorRGB(0.1, 0.5, 0.1)
    doc.c.setLineWidth(0.8)
    doc.c.rect(x0, ytop - 5 * s * 1.35, 230, 5 * s * 1.35 + 4)
    doc.c.restoreState()
    for k, ln in enumerate(["Signature Not Verified", "Digitally signed by SYNTHETIC TEST CHAMBER",
                            f"Date: {issue.strftime('%Y.%m.%d')} {rng.randint(8, 20):02d}:{rng.randint(0, 59):02d}:00 EET",
                            "Reason: Synthetic test signature", "Location: Athens"]):
        put(doc, x0 + 4, ln, y=ytop - (k + 1) * s * 1.35, size=s)


def _place_and_protocol(doc, rng, issue, el):
    pr = f"{proto(rng, 7)}.{proto(rng, 7)}"
    x = doc.right - 170
    _, xe = put(doc, x, "Αθήνα," if el else "Athens,")
    put(doc, xe + 4, dmy(issue), name="issue_date", normalized=issue.isoformat())
    doc.space(1)
    labelled(doc, x, "Αριθ.Πρωτ.:" if el else "Prot. No.:", pr, name="protocol_number")
    doc.space(1.2)
    return pr


def _company_block(doc, co, el, rng, full=True):
    euid = f"ELGEMI.{co['gemi']}"
    form = FORM_LONG.get(co["legal_form"], co["legal_form"])
    rows = [("Αριθμός Γ.Ε.ΜΗ." if el else "G.E.MI. No.", "gemi_number", co["gemi"], None),
            ("EUID", "euid", euid, None),
            ("Νομική Μορφή" if el else "Legal form", "legal_form", form if el else ids.translit(form), None),
            ("Επωνυμία" if el else "Name", "legal_name", co["legal_name_long"] if el else co["legal_name_en"], co["legal_name"])]
    if full:
        rows.append(("Επωνυμία με λατινικούς χαρακτήρες" if el else "Name in Latin characters", "legal_name_latin",
                     co["legal_name_en"] if rng.random() < 0.6 else None, None))
        rows.append(("Διακριτικοί Τίτλοι" if el else "Distinctive titles", "distinctive_title",
                     co["distinctive_title"] if el else ids.translit(co["distinctive_title"]), None))
    rows.append(("Α.Φ.Μ." if el else "Tax ID (AFM)", "afm", co["afm"], None))
    rows.append(("Κατάσταση" if el else "Status", "status", "Ενεργή" if el else "Active", "active"))
    if full:
        rows.append(("Ημ/νία Σύστασης" if el else "Date of incorporation", "registration_date",
                     dmy(co["registration_date"]), co["registration_date"].isoformat()))
        rows.append(("Ημ/νια Απογραφής ή εγγραφής στο Γ.Ε.ΜΗ." if el else "Date of registration in G.E.MI.",
                     "gemi_registration_date", dmy(co["registration_date"]), co["registration_date"].isoformat()))
        rows.append(("Διάρκεια" if el else "Duration", "duration", "Αορίστου" if el else "Indefinite", None))
        rows.append(("Ημερομηνία λήξης" if el else "Expiry date", "expiry_date", None, None))
    rows.append(("Διεύθυνση" if el else "Address", "address", co["address"] if el else co["address_en"], co["address"]))
    if full:
        rows.append(("Ιστοσελίδα" if el else "Website", "website", f"www.{ids.translit(co['distinctive_title']).lower()}.example", None))
    for label, name, value, norm in rows:
        doc.field(label, name, value, norm)


def _registry_table(doc, rng, co, issue, el, min_pages):
    s = doc.size - 1
    cols = [doc.left, doc.left + 70, doc.left + 310, doc.left + 380]
    sub_w = cols[2] - cols[1] - 10
    heads = ["Ημερομηνία", "Θέμα", "Κ.Α.Κ.", "Κατάσταση"] if el else ["Date", "Subject", "Reg. code", "Status"]

    def header():
        for x, h in zip(cols, heads):
            put(doc, x, h, bold=True, size=s)
        hline(doc, doc.y - s * 0.5)
        doc.y -= s * 1.6

    header()
    subjects = SUBJECTS if el else SUBJECTS_EN
    d = co["registration_date"]
    i = 0
    on_last = 0
    while doc.page < min_pages or on_last < 3:
        text = subjects[rng.randrange(len(subjects))].format(year=min(d.year, issue.year - 1))
        lines = wrap(text, sub_w, doc.font, s)
        need = len(lines) * s * 1.3 + s
        if doc.y - need < 80:
            doc.new_page()
            header()
        put(doc, cols[0], dmy(d), size=s, name=f"registry[{i}].date", normalized=d.isoformat())
        lines_at(doc, cols[1], lines, size=s, name=f"registry[{i}].subject")
        put(doc, cols[2], proto(rng, 7), size=s, name=f"registry[{i}].code")
        put(doc, cols[3], "Καταχωρίστηκε" if el else "Registered", size=s)
        doc.y -= len(lines) * s * 1.3 + s * 0.5
        i += 1
        if doc.page == min_pages:
            on_last += 1
        step = max(20, (issue - d).days // 30)
        d = d + dt.timedelta(days=rng.randint(10, step))
        if d >= issue:
            d = issue - dt.timedelta(days=rng.randint(30, 60))
    return i


def gemi_general_certificate(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    el = lang == "el"
    if el:
        _signature_box(doc, rng, issue)
        _issuer(doc, rng, el)
    else:
        doc.text("TRANSLATION FROM GREEK", bold=True, size=doc.size + 1, center=True)
        doc.text("Synthetic Translation Office (TEST) · Certified translation", size=doc.size - 1, center=True)
        doc.space(0.6)
        _issuer(doc, rng, el)
    doc.space(0.4)
    _place_and_protocol(doc, rng, issue, el)
    doc.text("ΓΕΝΙΚΟ ΠΙΣΤΟΠΟΙΗΤΙΚΟ" if el else "GENERAL CERTIFICATE", bold=True, size=doc.size + 3, center=True)
    doc.space(0.4)
    doc.paragraph((f"Η Υπηρεσία Γ.Ε.ΜΗ., σύμφωνα με τις διατάξεις του ν. 4919/2022, πιστοποιεί ότι η εταιρεία "
                   f"«{co['legal_name_long']}» είναι καταχωρισμένη στο Γενικό Εμπορικό Μητρώο με τα κατωτέρω στοιχεία:") if el else
                  (f"The G.E.MI. Office, under law 4919/2022, certifies that the company «{co['legal_name_en']}» is "
                   f"registered in the General Commercial Registry with the details below:"))
    doc.space(0.4)
    doc.text("1. Στοιχεία Εταιρείας" if el else "1. Company details", bold=True)
    _company_block(doc, co, el, rng, full=True)
    doc.space(0.4)
    doc.text("2. Ιστορικότητα νομικής μορφής και κατάστασης εταιρείας" if el else "2. History of legal form and status", bold=True)
    form = FORM_LONG.get(co["legal_form"], co["legal_form"])
    for a, b in [("Νομική Μορφή" if el else "Legal form", "Από" if el else "From"),
                 (form if el else ids.translit(form), dmy(co["registration_date"])),
                 ("Κατάσταση" if el else "Status", "Από" if el else "From"),
                 ("Ενεργή" if el else "Active", dmy(co["registration_date"]))]:
        doc.ensure(doc.lead)
        put(doc, doc.left + 10, a, size=doc.size - 1)
        put(doc, doc.left + 260, b, size=doc.size - 1)
        doc.y -= doc.size * 1.4
    doc.space(0.5)
    doc.ensure(doc.lead * 3)
    doc.text("3. Καταχωρίσεις" if el else "3. Registry entries", bold=True)
    _registry_table(doc, rng, co, issue, el, min_pages=3 if el else 1)
    doc.ensure(doc.lead * 4)
    doc.paragraph("Το παρόν εκδίδεται ύστερα από αίτηση του ενδιαφερομένου αποκλειστικά για δική του/της νόμιμη χρήση. "
                  "Η γνησιότητα ελέγχεται στη διεύθυνση που αναγράφεται στο έγγραφο (συνθετικό)." if el else
                  "Issued at the request of the interested party exclusively for their own lawful use. "
                  "Certified true translation of the attached Greek document (synthetic).", size=doc.size - 1)
    if not el:
        doc.stamp(["SYNTHETIC", "TRANSLATION", "TEST"])
    return {"issue_date": issue, "valid_until": None,
            "validity_rule": "no expiry printed; tender rule: issued within 30 days before submission"}


REPRESENTATION = ["Μόνος/η", "Από κοινού", "Χωριστά"]
REPRESENTATION_EN = {"Μόνος/η": "Solely", "Από κοινού": "Jointly", "Χωριστά": "Severally"}


def representation_certificate(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    el = lang == "el"
    if not el:
        doc.text("TRANSLATION FROM GREEK", bold=True, size=doc.size + 1, center=True)
        doc.space(0.4)
    _issuer(doc, rng, el, with_department=True)
    doc.space(0.4)
    _place_and_protocol(doc, rng, issue, el)
    doc.text("ΠΙΣΤΟΠΟΙΗΤΙΚΟ ΕΚΠΡΟΣΩΠΗΣΗΣ" if el else "CERTIFICATE OF REPRESENTATION", bold=True, size=doc.size + 3, center=True)
    doc.space(0.4)
    doc.paragraph(f"Πιστοποιείται ότι η ισχύουσα διαχείριση και η εκπροσώπηση της εταιρείας «{co['legal_name_long']}» "
                  f"έχουν ως εξής:" if el else
                  f"It is certified that the current management and representation of «{co['legal_name_en']}» are as follows:")
    doc.space(0.3)
    doc.text("1. Στοιχεία Εταιρείας" if el else "1. Company details", bold=True)
    _company_block(doc, co, el, rng, full=False)
    doc.space(0.4)
    doc.text("2. Διαχείριση και εκπροσώπηση της εταιρείας" if el else "2. Management and representation", bold=True)
    doc.text("Φυσικά Πρόσωπα" if el else "Natural persons", size=doc.size - 0.5)
    s = 7.5
    lead = s * 1.3
    widths = [92, 72, 52, 88, 68, 98]
    xs = [doc.left]
    for w in widths[:-1]:
        xs.append(xs[-1] + w)
    heads = ["Ονοματεπώνυμο", "Πατρώνυμο", "Α.Φ.Μ.", "Ιδιότητα", "Εκπροσώπηση", "Θητεία"] if el else \
        ["Full name", "Father's name", "Tax ID", "Capacity", "Representation", "Term"]
    doc.ensure(lead * 8)
    for x, h in zip(xs, heads):
        put(doc, x, h, bold=True, size=s)
    hline(doc, doc.y - s * 0.6)
    doc.y -= lead * 1.6
    for i, r in enumerate(co["representatives"]):
        surname, first = (caps(r["surname"]), caps(r["first_name"])) if el else \
            (ids.translit(r["surname"]).upper(), ids.translit(r["first_name"]).upper())
        role = r["role"] if el else ids.ROLES_EN[r["role"]]
        rep = REPRESENTATION[i % len(REPRESENTATION)] if len(co["representatives"]) > 1 else REPRESENTATION[0]
        rep = rep if el else REPRESENTATION_EN[rep]
        role_lines = wrap(role, widths[3] - 6, doc.font, s)
        rep_lines = wrap(rep, widths[4] - 6, doc.font, s)
        term_rest = ["(αορίστου", "διάρκειας)"] if el else ["(indefinite", "term)"]
        n = max(2, len(role_lines), len(rep_lines), 1 + len(term_rest))
        doc.ensure(n * lead + lead)
        lines_at(doc, xs[0], [surname, first], size=s, lead=lead, name=f"representatives[{i}].name",
                 normalized=f"{r['first_name']} {r['surname']}", pii="name")
        father = caps(r["father_name"]) if el else ids.translit(r["father_name"]).upper()
        fs = s
        while pdfmetrics.stringWidth(father, doc.font, fs) > widths[1] - 8 and fs > 5:
            fs -= 0.5
        put(doc, xs[1], father, size=fs, name=f"representatives[{i}].father_name", normalized=r["father_name"], pii="family")
        put(doc, xs[2], r["afm"], size=s, name=f"representatives[{i}].afm", pii="tax_id")
        lines_at(doc, xs[3], role_lines, size=s, lead=lead, name=f"representatives[{i}].role", normalized=r["role"])
        lines_at(doc, xs[4], rep_lines, size=s, lead=lead, name=f"representatives[{i}].representation")
        _, xe = put(doc, xs[5], "Από" if el else "From", size=s)
        put(doc, xe + 3, dmy(r["from"]), size=s, name=f"representatives[{i}].from", normalized=r["from"].isoformat())
        lines_at(doc, xs[5], term_rest, y=doc.y - lead, size=s, lead=lead)
        doc.y -= n * lead
        hline(doc, doc.y + lead * 0.4, width=0.3)
        doc.y -= lead * 0.6
    doc.space(0.6)
    doc.paragraph("Το παρόν εκδίδεται για κάθε νόμιμη χρήση." if el else "Issued for any lawful use.")
    doc.space(0.8)
    official = ids.person(rng)
    doc.text("Ο/Η Προϊστάμενος/η" if el else "The Head of Department", x=doc.right - 180)
    doc.text(f"{official['first_name']} {official['surname']}" if el else
             f"{ids.translit(official['first_name'])} {ids.translit(official['surname'])}", x=doc.right - 180)
    return {"issue_date": issue, "valid_until": None,
            "validity_rule": "no expiry printed; tender rule: issued within 30 days before submission"}


# -- solemn declaration (gov.gr grid) --------------------------------------------------
def solemn_declaration(doc, co, lang, rng, opts):
    issue = opts["issue_date"]
    p = co["representatives"][0]
    s = doc.size
    code = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz0123456789_-") for _ in range(22))
    put(doc, doc.left, f"Κωδικός: {code}", size=s - 1)
    doc.space(1.2)
    doc.text("Υπεύθυνη Δήλωση", bold=True, size=s + 4, center=True)
    doc.text("(άρθρο 8 Ν.1599/1986)", center=True)
    doc.space(0.3)
    doc.paragraph("Η ακρίβεια των στοιχείων που υποβάλλονται με αυτή τη δήλωση μπορεί να ελεγχθεί με βάση το αρχείο "
                  "άλλων υπηρεσιών (άρθρο 8 παρ. 4 Ν. 1599/1986).", size=s - 1.5)
    doc.space(0.4)
    ls = s - 2  # label size
    lead = ls * 1.25
    father = f"{p['father_name']} {p['father_surname']}"
    mother = f"{p['mother_name']} {ids.female_surname(rng.choice(ids.SURNAME_M))}"
    street, no, zp, city = split_address(p["address"])
    W = doc.right - doc.left
    rows = [
        [("Προς(1):", "recipient", opts.get("recipient", rng.choice(["ΕΔΥΤΕ Α.Ε.", "Αναθέτουσα Αρχή", "ΕΕΛΛΑΚ"])), None, None, 1.0)],
        [("Όνομα:", "declarant.first_name", p["first_name"], None, "name", 0.5),
         ("Επώνυμο:", "declarant.surname", p["surname"], None, "name", 0.5)],
        [("Όνομα και Επώνυμο Πατέρα:", "declarant.father_name", father, None, "family", 1.0)],
        [("Όνομα και Επώνυμο Μητέρας:", "declarant.mother_name", mother, None, "family", 1.0)],
        [("Ημερομηνία γέννησης(2):", "declarant.birth_date", dmy(p["birth_date"]), p["birth_date"].isoformat(), "birth_date", 1.0)],
        [("Τόπος Γέννησης:", "declarant.birth_place", p["birth_place"], None, "birth_place", 1.0)],
        [("Αριθμός Δελτίου Ταυτότητας:", "declarant.id_card", p["id_card"], p["id_card"].replace(" ", ""), "id_number", 0.55),
         ("Τηλ:", "declarant.phone", p["phone"], None, "phone", 0.45)],
        [("Τόπος Κατοικίας:", "declarant.residence", city, None, "address", 0.34),
         ("Οδός:", "declarant.street", street, None, "address", 0.3),
         ("Αριθ:", "declarant.street_number", no, None, "address", 0.14),
         ("ΤΚ:", "declarant.postcode", zp, None, "address", 0.22)],
        [("Δ/νση Ηλεκτρ. Ταχυδρομείου (Ε-mail):", "declarant.email", p["email"], None, "email", 0.6),
         ("ΑΦΜ:", "declarant.afm", p["afm"], None, "tax_id", 0.4)],
    ]
    if opts.get("amka"):
        rows.append([("ΑΜΚΑ:", "declarant.amka", p["amka"], None, "social_security_number", 1.0)])
    for row in rows:
        h = lead * 2 + ls * 0.8
        top = doc.y + ls * 1.2
        x = doc.left
        for label, name, value, norm, pii, frac in row:
            w = W * frac
            doc.c.setLineWidth(0.4)
            doc.c.rect(x - 3, top - h, w, h)
            lab_w = min(w * 0.45, 105) if len(row) > 1 else 120
            lab_lines = wrap(label, lab_w - 4, doc.font, ls)[:2]
            lines_at(doc, x, lab_lines, size=ls, lead=lead)
            vx = x + lab_w
            vsize = s - 0.5
            while pdfmetrics.stringWidth(value, doc.font, vsize) > w - lab_w - 6 and vsize > 6:
                vsize -= 0.5
            put(doc, vx, value, y=doc.y - lead * 0.5, size=vsize, name=name, normalized=norm, pii=pii)
            x += w
        doc.y -= h
    doc.space(0.6)
    body = (f"Με ατομική μου ευθύνη και γνωρίζοντας τις κυρώσεις (3), που προβλέπονται από τις διατάξεις της παρ. 6 του "
            f"άρθρου 22 του Ν. 1599/1986, δηλώνω ότι: ως {p['role']} της εταιρείας «{co['legal_name']}» με Α.Φ.Μ. "
            f"{co['afm']}, " + rng.choice([
                "η εταιρεία δεν τελεί υπό πτώχευση, εκκαθάριση ή αναγκαστική διαχείριση.",
                "αποδέχομαι πλήρως και ανεπιφυλάκτως τους όρους της πρόσκλησης.",
                "τα στοιχεία του φακέλου είναι αληθή και ακριβή."]))
    doc.paragraph(body, name="declaration_text", size=s - 0.5)
    doc.space(0.8)
    labelled(doc, doc.right - 150, "Ημερομηνία:", dmy(issue), name="declaration_date", normalized=issue.isoformat())
    doc.space(1.2)
    doc.text("Ο - Η Δηλ.", x=doc.right - 150)
    doc.text(f"{p['first_name']} {p['surname']}", x=doc.right - 150)
    doc.space(0.8)
    for note in ["(1) Αναγράφεται από τον ενδιαφερόμενο πολίτη ή αρχή ή υπηρεσία του δημόσιου τομέα.",
                 "(2) Αναγράφεται ολογράφως.",
                 "(3) Ψευδής δήλωση τιμωρείται σύμφωνα με τις διατάξεις του άρθρου 22 του Ν. 1599/1986."]:
        doc.paragraph(note, size=s - 2.5)
    return {"issue_date": issue, "valid_until": None, "declarant_is_representative": True,
            "validity_rule": "no expiry; tender rule: dated after the call and before submission"}


# (doc_type, language, index) -> options. Each entry gives a digital and a scanned file.
VARIANTS = {
    "tax_clearance_certificate": [("el", {"requester": False, "purpose": 0}), ("el", {"requester": True, "purpose": 0}),
                                  ("el", {"requester": True, "purpose": 1})],
    "social_security_clearance_certificate": [("el", {"ame_blank": True}), ("el", {}), ("el", {})],
    "gemi_general_certificate": [("el", {}), ("el", {}), ("en", {})],
    "representation_certificate": [("el", {}), ("el", {}), ("en", {})],
    "solemn_declaration": [("el", {}), ("el", {"amka": True}), ("el", {})],
}
LAYOUTS = {
    "tax_clearance_certificate": tax_clearance,
    "social_security_clearance_certificate": social_security_clearance,
    "gemi_general_certificate": gemi_general_certificate,
    "representation_certificate": representation_certificate,
    "solemn_declaration": solemn_declaration,
}
