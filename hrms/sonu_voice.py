"""Sonu's voice: a few ways to say each thing, so he doesn't sound like a machine, and a savage mode.

Only the wording changes. Dates, numbers, balances, names and policy quotes come from the portal and
are never varied. Nothing here takes an action: a roast is words, and every change to data still needs
the person's own request and a confirm.

Savage mode is off unless the person turns it on in the chat. When someone swears at Sonu or teases
him, savage mode answers with a quick, cheeky comeback; with it off he stays calm. The comebacks are
written here by hand, so they never swear back, never touch anyone's looks, caste, religion, gender
or family, and never threaten. They only poke fun at the moment itself.
"""
from __future__ import annotations

import random
import re

# swearing and teasing aimed at Sonu, English and Hinglish, with common spellings
INSULT = re.compile(
    r"\b(chutiy\w*|chutiye|chutia|madarchod|mc|bc|bhenchod|behenchod|bhen ?chod|bsdk|bhosdi\w*|bhosad\w*|gandu|gaandu|"
    r"harami|haramkhor|kamina|kamine|kameena|kutta|kutte|kutiya|saala|saale|sala|sale|lodu|lode|lawde|lund|randi|"
    r"tatti|jhant\w*|ullu|gadha|gadhe|bewakoof|bevkoof|bewkoof|pagal|paagal|nalla|nikamma|nikamme|faltu|bekaar|bekar|"
    r"bakwas|dimag nahi|dimaag nahi|akal nahi|idiot|stupid|dumb|dumbo|moron|useless|loser|noob|trash|garbage|"
    r"shut ?up|chup kar|chup ho ja|fuck\w*|f\*+k|wtf|stfu|bitch|bastard|asshole|dick|crap|sucks?|worst|pathetic|"
    r"bot hai tu|tu bot|bot saala|ghatiya|bekar bot|useless bot)\b", re.I)

CALM = {
    "en": ["Easy there. I'm still here. What do you need?",
           "Rough day? Tell me what to sort out and I'll get on it.",
           "I'll let that one go. What can I do for you?",
           "No worries, I don't take it personally. What's the task?"],
    "hi": ["Arre chill karo, main yahin hoon. Bolo kya kaam hai?",
           "Lagta hai din bhaari hai. Batao kya set karna hai, main kar deta hoon.",
           "Chalo ye wala maaf kiya. Ab bolo kya madad karun?",
           "Koi na, main dil pe nahi leta. Kaam batao."],
}

ROAST = {
    "en": ["Bold words from someone who asked an HR bot for help. Go on, what do you need?",
           "That's the best you've got? My ice block has more bite. Anyway, what's the task?",
           "Typing that took more effort than applying for leave. Want me to do the easy part?",
           "I've been called worse by a printer. What can I do for you, champ?",
           "Save that energy for your standup. Now, what do you need?",
           "Wow, spicy. Sadly, spice doesn't count as leave balance. What's next?",
           "I'd roast you back, but HR asked me to be the mature one here. What do you need?",
           "Noted, and filed under 'things that won't get you a day off'. Anything useful?",
           "If sarcasm were a leave type, you'd have a full balance. What do you need?",
           "You're lucky I run on snowballs and not grudges. What's the plan?"],
    "hi": ["Itna gussa? Leave chahiye ya bas bhadaas nikalni thi? Bolo kya karun.",
           "Bas itna hi? Isse zyada tez to meri baraf ki silli hai. Kaam batao.",
           "Ye type karne me jitni mehnat ki, utne me leave lag jaati. Lagau?",
           "Mujhe printer ne bhi isse achhi gaali di hai. Chalo, kya kaam hai boss?",
           "Ye energy standup ke liye bacha ke rakho. Ab bolo kya chahiye?",
           "Wah, kya teekha bola. Par teekhapan leave balance me nahi judta. Aage bolo.",
           "Main bhi jawab de sakta tha, par HR ne bola tha samajhdaar ban ke rehna. Kaam batao.",
           "Note kar liya, 'is se chhutti nahi milegi' wali file me. Kuch kaam ki baat?",
           "Sarcasm agar leave type hoti to tumhara balance full rehta. Bolo kya karun?",
           "Shukar manao main snowball pe chalta hoon, gussa pe nahi. Kya plan hai?",
           "Itni mehnat gaali me, thodi si kaam me laga lete to aaj jaldi ghar jaate. Bolo?",
           "Arre wah, aaj to full form me ho. Chalo ye josh kisi kaam me lagate hain."],
}

PREFIX_ROAST = {
    "en": ["Rude, but fine.", "Charming as ever.", "I'll ignore the tone.", "Lovely manners."],
    "hi": ["Tameez ki chhutti pe ho kya? Khair.", "Pyaar se bhi bol sakte the, par theek hai.",
           "Tone pe baad me baat karenge.", "Aaj mood garam hai, koi na."],
}

CONFIRM = {
    "en": ["Here it is. Check and confirm.", "All set up. Give it a look and confirm.",
           "Done the paperwork. Just confirm below.", "Ready for you. Confirm if it looks right."],
    "hi": ["Ye raha. Check karke confirm karo.", "Sab set hai, ek baar dekh ke confirm karo.",
           "Form bhar diya hai, bas neeche confirm dabao.", "Taiyaar hai. Sahi lage to confirm kar do."],
}

HELLO = {
    "en": ["I'm good, thanks for asking, {first}! What can I do for you today?",
           "All good here, {first}. Just finished digging some ice. What do you need?",
           "Doing great, {first}! What shall we sort out today?"],
    "hi": ["Main badhiya hoon, {first}! Bataiye, aaj kya madad karun?",
           "Ekdum badhiya, {first}. Abhi baraf khod ke aaya hoon. Bolo kya karna hai?",
           "Sab badhiya, {first}! Aaj kya set karein?"],
}

THANKS = {
    "en": ["Anytime! Anything else?", "Happy to help. Need anything else?", "That's what I'm here for. More?"],
    "hi": ["Koi baat nahi! Aur kuch?", "Bas itna sa kaam tha? Aur batao.", "Hamesha hazir. Kuch aur?"],
}

# a small chat animation to go with the reply, purely visual
ROAST_ANIM = ["laugh", "music", "spin", "plane", "popper"]
CALM_ANIM = ["wave", "chai", "book", "coin"]


# roman Hindi words that English doesn't use; one of them is enough to answer in Hinglish
HI = set("""hai hain h ho hoon hu hun tha thi the kya kyu kyun kyon kaise kaisa kaisi kab kahan kaha kidhar kon kaun kitna kitni
kitne mera meri mere mujhe mujhko muje mjhe tera teri tere tujhe tujhko tu tum tumhara tumhari aap aapka aapki apna apni apne
hum humko hamara nahi nhi nahin na mat mt haan han haa hnn hn ji acha accha achha theek thik sahi galat bhai yaar yar bro
kar karo karna kr kro krna krdo kardo krde karde de dedo dena dijiye lagao laga lagado lagana lga lgao daal dalo daalo bhej bhejo
chahiye chaiye chahie chhutti chutti chuti kal aaj parso abhi jaldi baad pehle wala wali wale ke ki ko se pe par mein me bhi
aur ya lekin magar kuch koi sab sabko sabhi bas bohot bahut zyada kam bol bolo bata batao btao dikha dikhao samjha samjho suno sun
ruk ruko chal chalo jao aao gaya gayi ho gaya raha rahi rahe rha rhi karunga karungi sakta sakti sakte skta skti pata malum
sale saale sala saala chutiye chutiya chutia bsdk bc mc bhenchod madarchod gandu harami kamina kamine kutta kutte ullu gadha
pagal bewakoof bekar bekaar faltu bakwas nalla nikamma abe oye arre arey yrr""".split())
EN_ONLY = set("the is are was were what when where why how please can could would should will my your you i am it this that".split())


def hinglish(message: str) -> bool:
    words = [w for w in __import__("re").findall(r"[a-z]+", (message or "").lower())]
    if not words:
        return False
    hi = sum(w in HI for w in words)
    en = sum(w in EN_ONLY for w in words)
    return hi >= 1 and hi >= en * 0.5


def lang(hinglish: bool) -> str:
    return "hi" if hinglish else "en"


def pick(pool: dict, hinglish: bool, avoid: str | None = None, **fmt) -> str:
    options = pool[lang(hinglish)]
    choices = [o for o in options if o.format(**fmt) != avoid] or options
    return random.choice(choices).format(**fmt)


# someone telling Sonu about abuse they faced is never roasted: that's a complaint, not a tease
SERIOUS = re.compile(r"\b(posh|harass\w*|complain\w*|complaint|abuse\w*|gaali (deta|deti|dete|di|diya|de rha|de raha|de rahi)|"
                     r"(bolta|bolti|bola|boli|bolte|kehta|kehti|kaha|called me|calls me|said)\b|manager|colleague|boss|senior|"
                     r"team ?lead|tl|client|customer|bully\w*|threat\w*|dhamki|unsafe|darr?)\b", re.I)


def insult_in(message: str) -> bool:
    return bool(INSULT.search(message or "")) and not SERIOUS.search(message or "")


def without_insults(message: str) -> str:
    return re.sub(r"\s+", " ", INSULT.sub(" ", message)).strip(" ,.!?")


def comeback(message: str, hinglish: bool, savage: bool, last: str | None = None) -> dict:
    if savage:
        return {"reply": pick(ROAST, hinglish, last), "anim": random.choice(ROAST_ANIM), "mood": "savage"}
    return {"reply": pick(CALM, hinglish, last), "anim": random.choice(CALM_ANIM)}


def prefix(hinglish: bool, savage: bool) -> str:
    return pick(PREFIX_ROAST, hinglish) if savage else ""
