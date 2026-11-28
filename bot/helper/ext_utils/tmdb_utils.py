import re
from logging import getLogger
from asyncio import sleep
from httpx import AsyncClient, TimeoutException

from bot import config_dict

LOGGER = getLogger(__name__)

def apply_regex_rename(filename, pattern_str):
    if not pattern_str:
        return filename
    parts = pattern_str.strip().split("|")
    result = filename
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if ":" in part:
            pat, repl = part.split(":", 1)
        else:
            pat = part
            repl = ""
        try:
            result = re.sub(pat, repl, result)
        except re.error:
            continue
    if not result.strip():
        return filename
    return result

TMDB_MARKDOWN_LINK_REGEX = re.compile(r"\[+[^\]]*\]+\([^)]*\)")
TMDB_URL_REGEX = re.compile(r"https?://\S+", re.IGNORECASE)
TMDB_TG_LINK_REGEX = re.compile(r"\b(?:t|telegram)\.me/\S+", re.IGNORECASE)
TMDB_TG_USER_REGEX = re.compile(r"@\w+", re.IGNORECASE)
TMDB_EXT_REGEX = re.compile(r"\.(mkv|mp4|avi|mov|flv|webm|ts|m4v|wmv|iso|rar|zip|7z)\s*$", re.IGNORECASE)

TMDB_DOMAIN_REGEX = re.compile(
    r"\b(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|xyz|me|in|to|co|cc|info|tv|link|app|online|site|club|work|icu|top|vip|pro|sbs|io|dev|moe|ai|gg|sh|buzz|live|store|fun|space|tech|stream|watch|ws|biz|asia|cx|is|gd|bz|li|pub|rocks|zone|world|page|bio|uno|lat|win|bid|tube|click|rest|wiki|mobi|name)\b",
    re.IGNORECASE,
)
TMDB_WWW_REGEX = re.compile(r"\bwww\S*", re.IGNORECASE)
TMDB_CRC_REGEX = re.compile(r"\[[0-9a-f]{8}\]", re.IGNORECASE)
TMDB_ANIME_EP_REGEX = re.compile(r"(?:^|[\s._-])-(?:[\s._-])*0*(\d{1,4})(?:v\d+)?(?:[\s._-]|$)", re.IGNORECASE)
TMDB_CLEAN_DELIM = re.compile(r"[-_.]")
TMDB_SPACES_REGEX = re.compile(r"\s+")
TMDB_YEAR_REGEX = re.compile(r"\b(19\d{2}|20\d{2})\b")

TMDB_SEASON_SXX_EXX = re.compile(r"(?:^|[^\w])s0*(\d{1,2})[\s._-]*e0*(\d{1,4})(?:[^\w]|$)", re.IGNORECASE)
TMDB_SEASON_WORD = re.compile(r"\bseason\s*0*(\d{1,2})\b", re.IGNORECASE)
TMDB_SEASON_SIMPLE = re.compile(r"(?:^|[^\w])s0*(\d{1,2})(?:[^\w]|$)", re.IGNORECASE)
TMDB_EPISODE_REGEX = re.compile(r"(?:^|[^\w])(?:e\d{1,4}|ep\s*\d{1,4}|episode\s*\d{1,4})(?:[^\w]|$)", re.IGNORECASE)

TMDB_LEADING_TAG = re.compile(r"^\s*(\[[^\]]+\]|\([^)]+\))\s*")

TMDB_TAG_STRIP_REGEX = re.compile(
    r"\b(?:"
    r"2160p|1440p|1080p|1080i|720p|576p|480p|360p|240p|4k|8k|uhd|fhd|hd|sd|"
    r"web-?dl|web-?rip|bluray|blu-ray|bdrip|brrip|dvdrip|dvd|hdtv|hdrip|remux|camrip|telesync|"
    r"x264|x265|h264|h265|hevc|avc|xvid|divx|av1|10bit|8bit|10-bit|8-bit|"
    r"hdr10\+|hdr10|hdr|dovi|dv|"
    r"aac(?:\d\.\d)?|ac3|eac3|dts(?:-hd)?|truehd|ddp(?:\d\.\d)?|dd(?:\d\.\d)?|atmos|mp3|flac|opus|"
    r"dual(?:\s*audio)?|multi(?:\s*audio|\s*sub)?|multi|dual|"
    r"hindi|english|tamil|telugu|malayalam|kannada|bengali|marathi|gujarati|punjabi|japanese|korean|"
    r"sub|dub|subbed|dubbed|esub|esubs|softsub|hardsub|"
    r"repack|proper|uncensored|censored|batch|v[1-4]"
    r")\b",
    re.IGNORECASE,
)
TMDB_BRACKET_REGEX = re.compile(r"[\[\](){}]")

def _final_clean(title):
    title = TMDB_BRACKET_REGEX.sub("", title)
    title = TMDB_CLEAN_DELIM.sub(" ", title)
    title = TMDB_SPACES_REGEX.sub(" ", title)
    return title.strip()

def _clean_text_part(s):
    s = TMDB_MARKDOWN_LINK_REGEX.sub(" ", s)
    s = TMDB_URL_REGEX.sub(" ", s)
    s = TMDB_TG_LINK_REGEX.sub(" ", s)
    s = TMDB_TG_USER_REGEX.sub(" ", s)
    s = TMDB_DOMAIN_REGEX.sub(" ", s)
    s = TMDB_WWW_REGEX.sub(" ", s)
    s = TMDB_CRC_REGEX.sub(" ", s)
    s = TMDB_TAG_STRIP_REGEX.sub(" ", s)
    s = TMDB_ANIME_EP_REGEX.sub(" ", s)
    s = TMDB_BRACKET_REGEX.sub(" ", s)
    s = TMDB_CLEAN_DELIM.sub(" ", s)
    s = TMDB_TAG_STRIP_REGEX.sub(" ", s)
    s = TMDB_SPACES_REGEX.sub(" ", s)
    return s.strip()

def _extract_year(t):
    all_years = list(TMDB_YEAR_REGEX.finditer(t))
    if all_years:
        last_year_match = all_years[-1]
        year = last_year_match.group(0)
        if last_year_match.start() <= 1:
            t = t[last_year_match.end():].strip()
        else:
            t = t[: last_year_match.start()].strip()
        return t, year
    return t, None

def format_clean_poster_title(raw_title, rename_regex=None):
    from urllib.parse import unquote
    raw_title = unquote(raw_title)

    if rename_regex:
        try:
            raw_title = apply_regex_rename(raw_title, rename_regex)
        except Exception as e:
            LOGGER.warning(f"Failed to apply regex clean to TMDb title: {e}")

    t = raw_title

    # 1. Strip file extension first
    t = TMDB_EXT_REGEX.sub("", t)

    # 2. Strip markdown links early: [[site.com](url)] or [text](url)
    t = TMDB_MARKDOWN_LINK_REGEX.sub(" ", t)

    # 3. Strip raw URLs, Telegram links, Telegram @mentions, CRC hashes, and domains
    t = TMDB_URL_REGEX.sub(" ", t)
    t = TMDB_TG_LINK_REGEX.sub(" ", t)
    t = TMDB_TG_USER_REGEX.sub(" ", t)
    t = TMDB_DOMAIN_REGEX.sub(" ", t)
    t = TMDB_WWW_REGEX.sub(" ", t)
    t = TMDB_CRC_REGEX.sub(" ", t)

    # 4. Strip leading bracket tags repeatedly if they are NOT season/episode
    while True:
        m = TMDB_LEADING_TAG.match(t)
        if not m:
            break
        tag_content = m.group(1)
        if (
            TMDB_SEASON_SXX_EXX.search(tag_content)
            or TMDB_SEASON_WORD.search(tag_content)
            or TMDB_EPISODE_REGEX.search(tag_content)
        ):
            break
        t = t[m.end():].strip()

    # 5. Look for Season SxxExx
    match = TMDB_SEASON_SXX_EXX.search(t)
    if match:
        season = f"Season {int(match.group(1))}"
        before = _clean_text_part(t[: match.start()])
        after = _clean_text_part(t[match.end():])

        if before and not after:
            title = before
        elif not before and after:
            title = after
        elif before and after:
            title = before
        else:
            title = t
        title, year = _extract_year(title)
        return _final_clean(title), season, year

    # 6. Look for "Season X"
    match = TMDB_SEASON_WORD.search(t)
    if match:
        season = f"Season {int(match.group(1))}"
        before = _clean_text_part(t[: match.start()])
        after = _clean_text_part(t[match.end():])
        title = before if before else after
        title, year = _extract_year(title)
        return _final_clean(title), season, year

    # 7. Look for simple "S01"
    match = TMDB_SEASON_SIMPLE.search(t)
    if match:
        season = f"Season {int(match.group(1))}"
        before = _clean_text_part(t[: match.start()])
        after = _clean_text_part(t[match.end():])
        title = before if before else after
        title, year = _extract_year(title)
        return _final_clean(title), season, year

    # 8. Check for Episode regex (e.g. E01, Ep 01)
    match = TMDB_EPISODE_REGEX.search(t)
    if match:
        before = _clean_text_part(t[: match.start()])
        after = _clean_text_part(t[match.end():])
        t = before if before else after
    else:
        t = _clean_text_part(t)

    t, year = _extract_year(t)
    return _final_clean(t), None, year

async def get_tmdb_poster_link(title, year=None, as_doc=False):
    access_token = config_dict.get("TMDB_ACCESS_TOKEN", "").strip()
    if not access_token:
        LOGGER.warning("TMDB_ACCESS_TOKEN not configured, skipping TMDb lookup")
        return None

    try:
        headers = {"accept": "application/json"}
        params = {
            "query": title,
            "include_adult": "false",
            "language": "en-US",
            "page": "1",
        }
        
        # If token is short, it's an API Key (v3). If it's very long, it's a Read Access Token (v4 Bearer).
        if len(access_token) < 50:
            params["api_key"] = access_token
        else:
            headers["Authorization"] = f"Bearer {access_token}"

        search_url = "https://api.themoviedb.org/3/search/multi"
        if year:
            params["year"] = year

        for attempt in range(3):
            try:
                async with AsyncClient(timeout=10) as client:
                    resp = await client.get(search_url, params=params, headers=headers)
                    if resp.status_code == 200:
                        data = resp.json()
                        results = data.get("results", [])
                        if not results and year and "year" in params:
                            del params["year"]
                            retry_resp = await client.get(search_url, params=params, headers=headers)
                            if retry_resp.status_code == 200:
                                data = retry_resp.json()
                                results = data.get("results", [])
                        if not results:
                            LOGGER.info(f"No TMDb results for '{title}'")
                            return None

                        first_result = results[0]
                        tmdb_id = first_result.get("id")
                        media_type = first_result.get("media_type", "movie")
                        result_name = first_result.get("title") or first_result.get("name")

                        if media_type == "person":
                            LOGGER.info(f"TMDb result is a person, skipping: {result_name}")
                            return None

                        images_url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}/images"
                        images_params = {
                            "include_image_languages": "en,null",
                        }
                        if len(access_token) < 50:
                            images_params["api_key"] = access_token
                            
                        img_resp = await client.get(images_url, params=images_params, headers=headers)

                        if img_resp.status_code == 200:
                            img_data = img_resp.json()
                            backdrops = img_data.get("backdrops", [])
                            posters = img_data.get("posters", [])

                            en_backdrops = [b for b in backdrops if b.get("iso_639_1") == "en"]
                            clean_backdrops = [b for b in backdrops if b.get("iso_639_1") is None]
                            en_posters = [p for p in posters if p.get("iso_639_1") == "en"]
                            other_posters = [p for p in posters if p.get("iso_639_1") is None]

                            image_path = None
                            image_type = "unknown"

                            if as_doc:
                                if en_posters:
                                    image_path = en_posters[0]["file_path"]
                                    image_type = "poster (en)"
                                elif other_posters:
                                    image_path = other_posters[0]["file_path"]
                                    image_type = "poster (clean)"
                                elif posters:
                                    image_path = posters[0]["file_path"]
                                    image_type = "poster (other)"
                                elif en_backdrops:
                                    image_path = en_backdrops[0]["file_path"]
                                    image_type = "backdrop (en)"
                                elif clean_backdrops:
                                    image_path = clean_backdrops[0]["file_path"]
                                    image_type = "backdrop (clean)"
                            else:
                                if en_backdrops:
                                    image_path = en_backdrops[0]["file_path"]
                                    image_type = "landscape (en)"
                                elif clean_backdrops:
                                    image_path = clean_backdrops[0]["file_path"]
                                    image_type = "landscape (clean)"
                                elif backdrops:
                                    image_path = backdrops[0]["file_path"]
                                    image_type = "landscape (other)"
                                elif en_posters:
                                    image_path = en_posters[0]["file_path"]
                                    image_type = "poster (en)"
                                elif posters:
                                    image_path = posters[0]["file_path"]
                                    image_type = "poster (fallback)"

                            if image_path:
                                poster_url = f"https://image.tmdb.org/t/p/original{image_path}"
                                LOGGER.info(f"Found TMDb {image_type}: {result_name}")
                                return poster_url

                        LOGGER.info("Images endpoint failed, using search fallback")
                        backdrop_path = first_result.get("backdrop_path")
                        poster_path = first_result.get("poster_path")
                        fallback = (poster_path or backdrop_path) if as_doc else (backdrop_path or poster_path)
                        
                        if fallback:
                            LOGGER.info(f"Found TMDb fallback image: {result_name}")
                            return f"https://image.tmdb.org/t/p/original{fallback}"

                        LOGGER.info(f"No images available for '{title}' on TMDb")
                        return None

                    elif resp.status_code == 401:
                        LOGGER.warning("TMDb authentication failed. Check your token")
                        return None
                    elif resp.status_code >= 500:
                        LOGGER.warning(f"TMDb server error {resp.status_code} (attempt {attempt + 1}/3)")
                        await sleep(2)
                    else:
                        LOGGER.warning(f"TMDb API returned status {resp.status_code} for '{title}'")
                        return None

            except TimeoutException:
                LOGGER.warning(f"Timeout on attempt {attempt + 1}/3 for TMDb API")
            except Exception as e:
                LOGGER.warning(f"Client error on attempt {attempt + 1}/3: {e}")
            await sleep(1)

    except Exception as e:
        LOGGER.error(f"TMDb API error for '{title}': {e}")
    return None

async def get_final_poster_url(raw_filename, as_doc=False, rename_regex=None):
    title, season, year = format_clean_poster_title(raw_filename, rename_regex)
    if not title or len(title.strip()) < 2:
        LOGGER.info(f"Title too short for TMDb search: '{title}'")
        return None
    LOGGER.info(f"Poster search title: {title}")
    if season:
        LOGGER.info(f"Season extracted: {season}")
    if year:
        LOGGER.info(f"Year extracted: {year}")

    poster_url = await get_tmdb_poster_link(title, year, as_doc)
    if poster_url:
        LOGGER.info("Poster found via TMDb API")
        return poster_url

    LOGGER.info("No poster found from TMDb")
    return None
