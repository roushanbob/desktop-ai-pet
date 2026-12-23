"""Lightweight fallback for offline Hindi transcription. Common spellings first."""
import re
WORDS = dict(zip("मैं तुम हम है हैं नहीं और आज मेरा नाम क्या कैसे आप कल ठीक हूं हूँ रहा रही करो हो के की का में यह एक से लिए भी".split(),
                 "main tum hum hai hain nahi aur aaj mera naam kya kaise aap kal theek hoon hoon raha rahi karo ho ke ki ka mein yeh ek se liye bhi".split()))
CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहड़",
                "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h d".split()))
MARKS = dict(zip("ािीुूृेैोौ","a i ee u oo ri e ai o au".split()))
OTHER = dict(zip("अआइईउऊऋएऐओऔंँः","a aa i ee u oo ri e ai o au n n h".split()))
OTHER.update({chr(0x966+i):str(i) for i in range(10)})
OTHER.update({"।":".","्":"","़":""})

def word(match):
    w=match.group()
    if w in WORDS:
        return WORDS[w]
    result=[]
    for i,ch in enumerate(w):
        if ch in CONS:
            result.append(CONS[ch])
            if i+1<len(w) and w[i+1] not in MARKS and w[i+1]!="्":
                result.append("a")
        else:
            result.append(MARKS.get(ch,OTHER.get(ch,ch)))
    return "".join(result)

def romanize(text):
    return re.sub("[ऀ-ॿ]+",word,text)

