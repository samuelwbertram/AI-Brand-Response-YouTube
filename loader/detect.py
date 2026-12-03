"""YouTube AI call-out flags: a line-by-line Python port of Muru's flag_ai_comments.R (Oct 2026).

The rules are a high-recall SCREEN (measurement plan, Stage 2), not a final measure:
hits still go to LLM coding and hand checks before analysis.

Each comment gets:
  ai_mention     - mentions AI at all
  accuse_video   - says the video / voice / ad / script etc. is AI (not a comment)
  ai_disclosed   - the commenter pastes or discloses their own AI output
  accuse_comment - calls another comment or commenter AI-written or a bot (the call-out)
  accuse_kind    - 'ai' or 'bot'
  accuse_conf    - 'high' or 'medium'
  accuse_scope   - 'specific_comment', 'comment_section' or 'unclear'
  accuse_rules   - which of Muru's rules fired, e.g. 'you_are_ai;sounds_like_ai;'
"""
import re

FLAG_COLUMNS = ["ai_mention", "accuse_video", "ai_disclosed", "accuse_comment",
                "accuse_kind", "accuse_conf", "accuse_scope", "accuse_rules"]

C = re.compile
BROAD = C(r"(?i)(?<![a-z])(a\.?i\.?)(?![a-z])|artificial intelligence|chat\s?gpt|\bgpt[- ]?\d|\bllms?\b|chatbot"
          r"|\bbots?\b|\bbotted\b|gemini|copilot|\bclaude\b|grok|generated|slop|language model")

AI = r"(?:ai|a\.i\.?|chat ?gpt|gpt|chatbot|llm|bot)"       # AI incl. bot
AIo = r"(?:ai|a\.i\.?|chat ?gpt|gpt|chatbot|llm)"           # AI only
CN = r"(?:comments?|repl(?:y|ies)|responses?|posts?|paragraph|essay|accounts?|profiles?|commenters?|text)"
VID = (r"(?:video|vid|voice|voiceover|narrat\w*|thumbnail|script|channel|ad|advert\w*|commercial|animation"
       r"|images?|picture|pic|photo|art|music|song|edit|footage|trailer|clip|graphics?|title|article|book"
       r"|website|interview)")

MENTION_CASE = C(r"(?<![A-Za-z])A\.?I\.?(?![A-Za-z])")
MENTION = C(r"(?<![a-z])ai(?![a-z])|artificial intelligence|chat ?gpt|\bgpt|\bllms?\b|chatbot|language model"
            r"|\bgemini\b|\bcopilot\b|\bclaude\b")
VIDEO_1 = C(r"\b" + VID + r"\b[^.?!]{0,25}\b" + AIo + r"\b|\b" + AIo
            + r"[- ]?(?:generated|made|created|written)?[- ]?" + VID + r"\b")
VIDEO_2 = C(r"^\W*(?:is )?(?:this|that|it|he|she|this guy)(?: is| 's|'s)? (?:an? )?(?:ai|a\.i)\W*$")
DISCLOSED = C(r"as an ai language model|as an ai,? i (?:can'?t|cannot|don'?t|do not)|as a (?:large )?language model"
              r"|regenerate response|(?:google|gemini|grok|chat ?gpt|copilot)(?: ai)? (?:response|overview|answer|says)\s*:"
              r"|\bai (?:response|overview|answer)\s*:|according to (?:chat ?gpt|gpt|grok|gemini|copilot|claude)\b"
              r"|i asked (?:chat ?gpt|gpt|grok|gemini|copilot|claude|ai)\b"
              r"|this comment (?:was|is) (?:ai|chat ?gpt)[- ](?:generated|written)")

NOUN_IS_AI = C(r"\b(?:this|that|your|ur|these|those|top|his|her|their|every|all|many|most|half|so many|lots of"
               r"|full of)\s+(?:\w+\s+){0,2}" + CN + r"\s+(?:is|was|are|were|sounds?|reads?|looks?|seems?|feels?)"
               r"\s+(?:\w+\s+){0,2}(?:an?\s+)?" + AI + r"\b")
AI_NOUN_1 = C(r"\b(?:" + AI + r")[- ]?(?:generated|written|made)?\s*(?:comments?|repl(?:y|ies)|accounts?"
              r"|commenters?|profiles?)\b")
AI_NOUN_2 = C(r"\b(?:" + AI + r")[- ](?:generated|written)\s*(?:responses?|posts?|text|paragraph|essay)\b"
              r"|\b(?:chat ?gpt|gpt|bot) responses?\b")
YOU_ARE_1 = C(r"\b(?:are you|you'?re|youre|you are|u are|u r|you must be|is (?:he|she|this guy|this person"
              r"|this account))\s+(?:just\s+|literally\s+|obviously\s+|clearly\s+|a real person or\s+)?(?:an?\s+)?"
              r"(?:bot|chat ?gpt|gpt|chatbot|ai bot|ai|a\.i\.?)"
              r"(?=\s*$|[?.!,]|\s(?:lol|lmao|or|account|comment|reply|response))")
YOU_ARE_2 = C(r"\bur\s+(?:an?\s+)?(?:bot|chat ?gpt|chatbot)\b")
REPLY_THIS = C(r"^\W*(?:@\S+\s*)?(?:is\s+)?(?:this|that|it)\s*(?:is|'s)?\s+(?:an?\s+)?(?:bot|chat ?gpt|ai)\W*$")
SOUNDS = C(r"\b(?:you|u|ur|this|that|it)\s+(?:\w+\s+)?(?:sound|sounds|write|writes|type|types|talk|talks|read"
           r"|reads)\s+(?:exactly\s+|just\s+|so\s+)?(?:like\s+)?(?:an?\s+)?" + AI + r"\b")
ADDRESS_1 = C(r"\b(?:nice try|thanks?|thank you|ok(?:ay)?|alright|good job|shut up)[, ]+(?:chat ?gpt|gpt|bot"
              r"|ai bot|chatbot)\b")
ADDRESS_2 = C(r"^\W*(?:@\S+\s*)?(?:ok(?:ay)?|sure|nice try|thanks?|hi|hello)?[, ]*bot\W*$")
ADDRESS_3 = C(r"^\W*(?:@\S+\s*)?(?:ok(?:ay)?|sure|nice try|thanks?|hi|hello)[, ]+chat ?gpt\W*$")
USED_AI = C(r"\b(?:you|u|he|she|they|did you|did u)\s+(?:\w+\s+)?(?:used?|using|ask(?:ed)?|cop(?:y|ied)"
            r"|paste[d]?)\s+(?:an?\s+)?" + AIo + r"\s+(?:to\s+)?(?:write|reply|respond|say|type|make|answer"
            r"|comment|post|generate)\s+(?:this|that|it|your|ur)\b")
WRITTEN_BY = C(r"\b(?:you|u|this|that|it|ur|your)\b(?:\s+\w+){0,3}\s+(?:written|generated|typed|wrote|composed)"
               r"\s+(?:by|with|using|via|through)\s+(?:an?\s+)?" + AIo + r"\b")
AHH_1 = C(r"\b(?:chat ?gpt|gpt|ai|bot)\s+(?:ahh?|ass)\s+(?:comment|reply|response|account|acc|text|paragraph"
          r"|answer)")
AHH_2 = C(r"\b(?:chat ?gpt|gpt|ai)\s+ahh?\b")
EM_DASH = C(r"\bem[- ]?dash")
SELF_LABEL = C(r"this comment (?:was|is) (?:ai|chat ?gpt)[- ](?:generated|written)")
TSTAMP = C(r"\b\d{1,2}:\d{2}\b")
STRONG_1 = C(r"\b(?:this|that|obvious(?:ly)?|absolute|an?|its|it'?s|another|holy|typical|such an?)\s+(?:\w+\s+)?"
             r"(?:" + AI + r")[- ]?(?:generated|written)?\s*(?:comments?|repl(?:y|ies)|accounts?|responses?)\b")
STRONG_2 = C(r"\b(?:" + AI + r")[- ](?:generated|written)\s+(?:comments?|repl(?:y|ies)|responses?)")
KIND_AI = C(r"\b" + AIo + r"\b|em[- ]?dash")
GENERAL = C(r"\b(?:these|those|top|every|all|many|most|half|so many|lots of|full of|the)\s+(?:\w+\s+){0,2}"
            r"(?:comments|replies|accounts|commenters)\b|\bcomments? section|\b(?:bot|ai) (?:comments|replies|accounts)\b")
WS = C(r"\s+")

EMPTY = {"ai_mention": False, "accuse_video": False, "ai_disclosed": False, "accuse_comment": False,
         "accuse_kind": None, "accuse_conf": None, "accuse_scope": None, "accuse_rules": None}


def flags(comment_text, is_reply):
    """Muru's rules for one comment. is_reply: True for a reply under another comment."""
    if not isinstance(comment_text, str) or not BROAD.search(comment_text):
        return dict(EMPTY)
    text = WS.sub(" ", comment_text)
    tl = text.lower()
    is_reply = bool(is_reply)
    accuse_video = bool(VIDEO_1.search(tl)) or (not is_reply and bool(VIDEO_2.search(tl)))
    r = {
        "noun_is_ai": bool(NOUN_IS_AI.search(tl)),
        "ai_noun": bool(AI_NOUN_1.search(tl)) or (is_reply and bool(AI_NOUN_2.search(tl))),
        "you_are_ai": bool(YOU_ARE_1.search(tl)) or bool(YOU_ARE_2.search(tl)),
        "reply_this_is_ai": is_reply and bool(REPLY_THIS.search(tl)),
        "sounds_like_ai": is_reply and not accuse_video and bool(SOUNDS.search(tl)),
        "address_ai": bool(ADDRESS_1.search(tl)) or (is_reply and bool(ADDRESS_2.search(tl)))
                      or (is_reply and bool(ADDRESS_3.search(tl))),
        "used_ai_to_write": is_reply and not accuse_video and bool(USED_AI.search(tl)),
        "written_by_ai": is_reply and not accuse_video and bool(WRITTEN_BY.search(tl)),
        "ai_ahh": bool(AHH_1.search(tl)) or (is_reply and bool(AHH_2.search(tl))),
        "em_dash": bool(EM_DASH.search(tl)),
    }
    hit = any(r.values()) and not SELF_LABEL.search(tl)
    hit = hit and not (TSTAMP.search(tl) and not r["noun_is_ai"])
    strong = (r["noun_is_ai"] or r["you_are_ai"] or r["sounds_like_ai"] or r["used_ai_to_write"]
              or r["written_by_ai"] or r["ai_ahh"] or r["address_ai"] or r["em_dash"]
              or bool(STRONG_1.search(tl)) or bool(STRONG_2.search(tl)))
    out = {
        "ai_mention": bool(MENTION_CASE.search(text)) or bool(MENTION.search(tl)),
        "accuse_video": accuse_video,
        "ai_disclosed": bool(DISCLOSED.search(tl)),
        "accuse_comment": hit,
        "accuse_kind": None, "accuse_conf": None, "accuse_scope": None, "accuse_rules": None,
    }
    if hit:
        out["accuse_rules"] = "".join(f"{k};" for k, v in r.items() if v)
        out["accuse_conf"] = "high" if strong else "medium"
        out["accuse_kind"] = "ai" if KIND_AI.search(tl) else "bot"
        out["accuse_scope"] = ("comment_section" if GENERAL.search(tl)
                               else "specific_comment" if is_reply else "unclear")
    return out


def add_flags(df, text_col="comment_text", reply_col=None):
    """Add the flag columns to a DataFrame. Without reply_col, a reply is a comment_id with a dot
    (YouTube reply ids are '<parent id>.<reply id>')."""
    if df is None or len(df) == 0:
        return df
    if reply_col:
        rep = df[reply_col].astype(str).str.lower().isin(["true", "1"])
    else:
        rep = df["comment_id"].astype(str).str.contains(".", regex=False)
    rows = [flags(t, r) for t, r in zip(df[text_col], rep)]
    for k in FLAG_COLUMNS:
        df[k] = [x[k] for x in rows]
    return df
