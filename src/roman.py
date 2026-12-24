# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Turns Hindi script into everyday Roman spelling, without any AI. Used so Hindi script never reaches the user."""
import re

CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
                "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l".split()))
NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "फ": "f", "ड": "d", "ढ": "dh", "य": "y"}
SPLIT = {"\u0958": "क\u093c", "\u0959": "ख\u093c", "\u095a": "ग\u093c", "\u095b": "ज\u093c", "\u095c": "ड\u093c",
         "\u095d": "ढ\u093c", "\u095e": "फ\u093c", "\u095f": "य\u093c"}
VOWEL = dict(zip("अआइईउऊएऐओऔऋऑऍ", "a aa i ee u oo e ai o au ri o e".split()))
SIGN = dict(zip("ािीुूेैोौृॉॅ", "aa i ee u oo e ai o au ri o e".split()))
WORDS = dict(p.split("=") for p in """में=mein मैं=main नहीं=nahi नही=nahi हूँ=hu हूं=hu है=hai हैं=hain यह=ye ये=ye वह=wo वो=wo
और=aur तो=toh कि=ki की=ki यहाँ=yahan यहां=yahan वहाँ=wahan वहां=wahan कहाँ=kahan कहां=kahan हाँ=haan हां=haan गए=gaye गये=gaye
गई=gayi गयी=gayi लिए=liye लिये=liye चाहिए=chahiye चाहिये=chahiye अच्छा=accha अच्छी=acchi अच्छे=acche क्यों=kyun क्यूँ=kyun
क्यूं=kyun बहुत=bahut कुछ=kuch भाई=bhai कोई=koi हुआ=hua हुई=hui हुए=hue आप=aap अब=ab सब=sab जो=jo दूँ=du दूं=du करूँ=karu करूं=karu
बोलूँ=bolu लूँ=lu लूं=lu पाऊंगा=paunga पाऊँगा=paunga आऊंगा=aunga आऊँगा=aunga जाऊंगा=jaunga जाऊँगा=jaunga करूंगा=karunga करूँगा=karunga
दूंगा=dunga दूँगा=dunga बजे=baje आओ=aao जाओ=jao बताओ=batao इंग्लिश=English हिंदी=Hindi हिन्दी=Hindi हिंग्लिश=Hinglish फाइल=file
मैसेज=message ईमेल=email प्रोजेक्ट=project टाइम=time सर=sir मैम=ma'am हेलो=hello हैलो=hello प्लीज=please प्लीज़=please ओके=ok
रिज्यूमे=resume रेज्यूमे=resume रिज़्यूमे=resume इनवॉइस=invoice रिपोर्ट=report फोटो=photo वीडियो=video नोट्स=notes फोल्डर=folder स्क्रीनशॉट=screenshot बायोडाटा=biodata असाइनमेंट=assignment ॐ=Om""".split())


def word(w):
    w = w.replace("\u0950", "ॐ")
    known = WORDS.get(w) or WORDS.get(w.replace("\u093c", ""))              # with or without the dot under a letter
    if known: return known
    units, i = [], 0                                          # [consonant, vowel, nasal]; vowel None = the unwritten "a"
    while i < len(w):
        c = w[i]; i += 1
        if c in CONS:
            s = CONS[c]
            if i < len(w) and w[i] == "\u093c": s = NUKTA.get(c, s); i += 1
            v = None
            if i < len(w) and w[i] in SIGN: v = SIGN[w[i]]; i += 1
            elif i < len(w) and w[i] == "\u094d": v = ""; i += 1
            units.append([s, v, ""])
        elif c in VOWEL: units.append(["", VOWEL[c], ""])
        elif c in "\u0902\u0901" and units: units[-1][2] = "n"
        elif c == "\u0903" and units: units[-1][2] = "h"
    if not units: return ""
    n = len(units)
    if n > 1 and units[-1][1] is None and not units[-1][2]: units[-1][1] = ""
    for k in range(n - 2, 0, -1):                             # the silent "a" inside words: karana becomes karna
        if units[k][1] is None and not units[k][2] and units[k - 1][1] != "" and units[k + 1][1] != "": units[k][1] = ""
    out = ""
    for k, (c, v, nasal) in enumerate(units):
        v = "a" if v is None else v
        if k == n - 1 and not nasal: v = {"aa": "a", "ee": "i", "oo": "u"}.get(v, v) if c or n > 1 else v
        if nasal == "n" and k < n - 1 and units[k + 1][0][:1] in ("p", "b", "m"): nasal = "m"
        out += c + v + nasal
    return out.replace("chchh", "cch")


# The other Indian scripts follow the same order as Hindi, 128 places apart.
SAME = {base + i: 0x900 + i for base in range(0x980, 0xD80, 0x80) for i in range(0x70)}
URDU = str.maketrans(dict(zip("ابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکكگلمنںوہهھءیيےئآؤ۔،؟",
                              "a b p t t s j ch h kh d d z r d z zh s sh s z t z a g f q k k g l m n n o h h h  i i e i aa o . , ?".split(" ")))) \
    | {i: None for i in range(0x64B, 0x660)}


def romanize(text):
    text = text.translate(SAME).translate(URDU)
    for a, b in SPLIT.items(): text = text.replace(a, b)
    text = text.replace("\u0964", ".").replace("\u0965", ".").translate({0x966 + i: str(i) for i in range(10)})
    text = re.sub(r"[\u0900-\u0963\u0970-\u097F]+", lambda m: word(m.group()), text)
    text = re.sub(r"[\u0600-\u06FF\u0900-\u0DFF]", "", text)            # nothing may slip through
    return re.sub(r"\s+([.,?!])", r"\1", text)
