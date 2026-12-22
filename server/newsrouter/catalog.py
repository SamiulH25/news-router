"""The outlets a new install starts with."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Country:
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class Outlet:
    url: str
    title: str
    country_code: str
    language: str = "en"


COUNTRIES: tuple[Country, ...] = (
    Country("CA", "Canada"),
    Country("US", "United States"),
    Country("GB", "United Kingdom"),
    Country("AU", "Australia"),
    Country("BD", "Bangladesh"),
    Country("IN", "India"),
    Country("DE", "Germany"),
    Country("FR", "France"),
    Country("JP", "Japan"),
    Country("WW", "International"),
    Country("IE", "Ireland"),
    Country("NZ", "New Zealand"),
    Country("ZA", "South Africa"),
    Country("SG", "Singapore"),
    Country("PK", "Pakistan"),
    Country("NG", "Nigeria"),
    Country("MX", "Mexico"),
    Country("ES", "Spain"),
    Country("IT", "Italy"),
    Country("NL", "Netherlands"),
    Country("PH", "Philippines"),
    Country("TH", "Thailand"),
    Country("MY", "Malaysia"),
    Country("HK", "Hong Kong"),
    Country("BR", "Brazil"),
)

OUTLETS: tuple[Outlet, ...] = (
    # Canada
    Outlet(
        url="https://www.cbc.ca/webfeed/rss/rss-topstories",
        title="CBC News",
        country_code="CA",
    ),
    Outlet(
        url="https://globalnews.ca/feed/",
        title="Global News",
        country_code="CA",
    ),
    Outlet(
        url="https://nationalpost.com/feed",
        title="National Post",
        country_code="CA",
    ),
    Outlet(
        url="https://www.thestar.com/search/?f=rss",
        title="Toronto Star",
        country_code="CA",
    ),
    # United States
    Outlet(
        url="https://feeds.npr.org/1001/rss.xml",
        title="NPR News",
        country_code="US",
    ),
    Outlet(
        url="https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
        title="The New York Times",
        country_code="US",
    ),
    Outlet(
        url="https://feeds.washingtonpost.com/rss/national",
        title="The Washington Post",
        country_code="US",
    ),
    Outlet(
        url="https://feeds.nbcnews.com/nbcnews/public/news",
        title="NBC News",
        country_code="US",
    ),
    # United Kingdom
    Outlet(
        url="http://feeds.bbci.co.uk/news/rss.xml",
        title="BBC News",
        country_code="GB",
    ),
    Outlet(
        url="https://www.theguardian.com/uk/rss",
        title="The Guardian",
        country_code="GB",
    ),
    Outlet(
        url="https://feeds.skynews.com/feeds/rss/home.xml",
        title="Sky News",
        country_code="GB",
    ),
    Outlet(
        url="https://www.independent.co.uk/news/uk/rss",
        title="The Independent",
        country_code="GB",
    ),
    # Australia
    Outlet(
        url="https://www.abc.net.au/news/feed/51120/rss.xml",
        title="ABC News",
        country_code="AU",
    ),
    Outlet(
        url="https://www.theguardian.com/australia-news/rss",
        title="The Guardian Australia",
        country_code="AU",
    ),
    Outlet(
        url="https://www.smh.com.au/rss/feed.xml",
        title="Sydney Morning Herald",
        country_code="AU",
    ),
    # Bangladesh
    Outlet(
        url="https://www.thedailystar.net/news/bangladesh/rss.xml",
        title="The Daily Star",
        country_code="BD",
    ),
    Outlet(
        url="https://www.dhakatribune.com/feed/",
        title="Dhaka Tribune",
        country_code="BD",
    ),
    # India
    Outlet(
        url="https://www.thehindu.com/news/national/feeder/default.rss",
        title="The Hindu",
        country_code="IN",
    ),
    Outlet(
        url="https://feeds.feedburner.com/ndtvnews-top-stories",
        title="NDTV",
        country_code="IN",
    ),
    Outlet(
        url="https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        title="Times of India",
        country_code="IN",
    ),
    # Germany
    Outlet(
        url="https://rss.dw.com/rdf/rss-en-all",
        title="Deutsche Welle (English)",
        country_code="DE",
    ),
    Outlet(
        url="https://www.spiegel.de/schlagzeilen/index.rss",
        title="Der Spiegel",
        country_code="DE",
        language="de",
    ),
    # France
    Outlet(
        url="https://www.lemonde.fr/rss/une.xml",
        title="Le Monde",
        country_code="FR",
        language="fr",
    ),
    Outlet(
        url="https://www.france24.com/en/rss",
        title="France 24 (English)",
        country_code="FR",
    ),
    # Japan
    Outlet(
        url="https://news.web.nhk/n-data/conf/na/rss/cat0.xml",
        title="NHK",
        country_code="JP",
        language="ja",
    ),
    Outlet(
        url="https://www.japantimes.co.jp/feed/",
        title="The Japan Times",
        country_code="JP",
    ),
    # International
    Outlet(
        url="https://www.aljazeera.com/xml/rss/all.xml",
        title="Al Jazeera English",
        country_code="WW",
    ),
    # Ireland
    Outlet(
        url="https://www.rte.ie/news/rss/news-headlines.xml",
        title="RTÉ News",
        country_code="IE",
    ),
    # New Zealand
    Outlet(
        url="https://www.stuff.co.nz/rss",
        title="Stuff",
        country_code="NZ",
    ),
    # South Africa
    Outlet(
        url="https://rss.iol.io/iol/news",
        title="IOL",
        country_code="ZA",
    ),
    # Singapore
    Outlet(
        url="https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml",
        title="CNA",
        country_code="SG",
    ),
    # Pakistan
    Outlet(
        url="https://www.dawn.com/feeds/home",
        title="Dawn",
        country_code="PK",
    ),
    # Nigeria
    Outlet(
        url="https://www.premiumtimesng.com/feed",
        title="Premium Times",
        country_code="NG",
    ),
    # Mexico
    Outlet(
        url="https://mexiconewsdaily.com/feed/",
        title="Mexico News Daily",
        country_code="MX",
    ),
    # Spain
    Outlet(
        url="https://feeds.elpais.com/mrss-s/pages/ep/site/english.elpais.com/portada",
        title="El País (English)",
        country_code="ES",
    ),
    # Italy
    Outlet(
        url="https://www.ansa.it/english/news/english_nr_rss.xml",
        title="ANSA (English)",
        country_code="IT",
    ),
    # Netherlands
    Outlet(
        url="https://feeds.nos.nl/nosnieuwsalgemeen",
        title="NOS",
        country_code="NL",
        language="nl",
    ),
    # Philippines
    Outlet(
        url="https://newsinfo.inquirer.net/feed",
        title="Philippine Daily Inquirer",
        country_code="PH",
    ),
    # Thailand
    Outlet(
        url="https://www.bangkokpost.com/rss/data/topstories.xml",
        title="Bangkok Post",
        country_code="TH",
    ),
    # Malaysia
    Outlet(
        url="https://www.malaymail.com/feed/rss",
        title="Malay Mail",
        country_code="MY",
    ),
    # Hong Kong
    Outlet(
        url="https://www.scmp.com/rss/91/feed",
        title="South China Morning Post",
        country_code="HK",
    ),
    # Brazil
    Outlet(
        url="https://g1.globo.com/rss/g1/",
        title="G1",
        country_code="BR",
        language="pt",
    ),
    Outlet(
        url="https://feeds.folha.uol.com.br/emcimadahora/rss091.xml",
        title="Folha de S.Paulo",
        country_code="BR",
        language="pt",
    ),
    Outlet(
        url="https://www.cbsnews.com/latest/rss/main",
        title="CBS News",
        country_code="US",
    ),
    Outlet(
        url="https://abcnews.go.com/abcnews/topstories",
        title="ABC News (US)",
        country_code="US",
    ),
    Outlet(
        url="https://moxie.foxnews.com/google-publisher/latest.xml",
        title="Fox News",
        country_code="US",
    ),
    Outlet(
        url="https://www.politico.com/rss/politicopicks.xml",
        title="Politico",
        country_code="US",
    ),
    Outlet(
        url="https://www.euronews.com/rss",
        title="Euronews",
        country_code="WW",
    ),
)
