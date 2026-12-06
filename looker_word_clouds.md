# Looker page 8: Call-out word clouds (YouTube + Steam)

Both queries are tested in BigQuery (6 Dec 2026). YouTube scans ~1.2 GB per refresh (same as the existing pages), Steam ~20 MB — at 12 h freshness that is roughly 2.5 GB/day extra, comfortably inside the sandbox's 1 TB/month.

## Steps in Looker Studio (once per chart)

1. Open the report → **Edit** → add a new page, name it **Call-out words**.
2. **Resource → Manage added data sources → Add a data source → BigQuery → Custom query** → project `ai-brand-response` → paste a query below. Name them `yt_callout_words` and `steam_callout_words`. Data freshness: 12 hours, Owner's credentials (same as the others).
3. On each new data source, turn **Community visualizations access** to **On** (it's a toggle in the data-source editor, top right).
4. **Insert → Community visualizations and components → + Explore more** → search **Word Cloud** → add it and allow it when asked.
5. Dimension: `word`. Metric: `n` (Sum). Rows: 100.
6. If the community gallery is blocked or you'd rather avoid third-party viz code, use **Insert → Treemap** with the same dimension and metric instead.

## Query 1 — YouTube call-out words

```sql
WITH stop AS (
  SELECT word FROM UNNEST(SPLIT(
    "the,and,a,an,of,to,in,is,it,that,this,i,you,he,she,they,we,was,are,be,been,being,have,has,had,do,does,did,not,no,for,on,with,as,at,by,from,or,but,if,so,then,than,too,very,can,could,will,would,should,shall,may,might,must,there,here,their,them,these,those,my,your,his,her,its,our,us,me,him,what,which,who,whom,when,where,why,how,all,any,both,each,few,more,most,other,some,such,only,own,same,just,now,out,up,down,over,under,again,further,once,about,against,between,into,through,during,before,after,above,below,off,because,until,while,am,were,get,got,also,one,two,even,many,much,really,think,know,see,way,say,said,going,go,goes,still,actually,someone,something,anything,everything,nothing,need,make,made,makes,making,look,looks,looking,want,wants,thing,things,back,never,always,keep,stop,first,right,well,oh,yeah,ok,okay,lol,lmao,bro,man,guys,im,dont,youre,isnt,thats,cant,didnt,doesnt,ive,youve,theyre,hes,shes,theres,whats,lets,aint,gonna,wanna,i'm,it's,don't,that's,you're,can't,didn't,doesn't,isn't,aren't,wasn't,weren't,won't,wouldn't,couldn't,shouldn't,i've,we've,they've,i'll,he's,she's,we're,they're,there's,what's,let's,ain't,don,ur,mas,de,que,en,la,el,es,un,una,los,las,se,le,lo,por,con,para,mi,tu,te,yo,na,ka,ng,sa,mga,ang,di,ba,ko,mo,ay,at,ni,pa,da,e,o,br,href,quot,amp,gt,lt,nbsp,www,http,https,com", ",")) AS word)
SELECT word, COUNT(*) AS n
FROM `ai-brand-response.youtube.callouts` c,
     UNNEST(REGEXP_EXTRACT_ALL(LOWER(c.comment_text), r"[a-z]+(?:'[a-z]+)*")) AS word
WHERE LENGTH(word) >= 2 AND word NOT IN (SELECT word FROM stop)
GROUP BY word ORDER BY n DESC LIMIT 100
```

Top of the cloud right now: **bot** (1,275), **ai** (363), comment/comments, accounts, **chatgpt** (51), **generated** (50), bots, real, fake, human, gpt, written, sounds, ahh, gemini, scam, **slop** (10).

## Query 2 — Steam call-out words

```sql
WITH stop AS (
  SELECT word FROM UNNEST(SPLIT(
    "the,and,a,an,of,to,in,is,it,that,this,i,you,he,she,they,we,was,are,be,been,being,have,has,had,do,does,did,not,no,for,on,with,as,at,by,from,or,but,if,so,then,than,too,very,can,could,will,would,should,shall,may,might,must,there,here,their,them,these,those,my,your,his,her,its,our,us,me,him,what,which,who,whom,when,where,why,how,all,any,both,each,few,more,most,other,some,such,only,own,same,just,now,out,up,down,over,under,again,further,once,about,against,between,into,through,during,before,after,above,below,off,because,until,while,am,were,get,got,also,one,two,even,many,much,really,think,know,see,way,say,said,going,go,goes,still,actually,someone,something,anything,everything,nothing,need,make,made,makes,making,look,looks,looking,want,wants,thing,things,back,never,always,keep,stop,first,right,well,oh,yeah,ok,okay,lol,lmao,bro,man,guys,im,dont,youre,isnt,thats,cant,didnt,doesnt,ive,youve,theyre,hes,shes,theres,whats,lets,aint,gonna,wanna,i'm,it's,don't,that's,you're,can't,didn't,doesn't,isn't,aren't,wasn't,weren't,won't,wouldn't,couldn't,shouldn't,i've,we've,they've,i'll,he's,she's,we're,they're,there's,what's,let's,ain't,don,ur,mas,de,que,en,la,el,es,un,una,los,las,se,le,lo,por,con,para,mi,tu,te,yo,na,ka,ng,sa,mga,ang,di,ba,ko,mo,ay,at,ni,pa,da,e,o,br,href,quot,amp,gt,lt,nbsp,www,http,https,com", ",")) AS word)
SELECT word, COUNT(*) AS n
FROM `ai-brand-response.steam.comments` c,
     UNNEST(REGEXP_EXTRACT_ALL(LOWER(c.comment_text), r"[a-z]+(?:'[a-z]+)*")) AS word
WHERE c.any_candidate
  AND LENGTH(word) >= 2 AND word NOT IN (SELECT word FROM stop)
GROUP BY word ORDER BY n DESC LIMIT 100
```

Top of the cloud right now: game, review, **ai** (346), **refund** (200), **paid** (119), **chatgpt** (113), **generated** (91), **slop** (89), **shill** (78), **bombing** (77), fake, bot, written, ubisoft. A visibly different vocabulary from YouTube — shill/paid/refund language versus YouTube's bot language.

## Notes

- Definitions match the report's existing pages: YouTube = `youtube.callouts` (accuse_comment), Steam = `steam.comments` where `any_candidate` (same filter as page 2).
- Custom queries, not views, so no 60-day view expiry.
- The stopword list also strips HTML remnants (br, href, quot…) and common Spanish/Tagalog function words that showed up in testing. To tune it later, just edit the comma-separated list.
