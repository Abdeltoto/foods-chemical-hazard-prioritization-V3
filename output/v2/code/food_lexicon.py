"""Food matrix and population lexicons (T4).

Terms are matched on folded tokens (substance_matcher.fold), longest first.
A term maps to one food_category / population_category of the T2 vocabulary.
NON_FOOD lists matrices that are not food (environment, human biomonitoring); records on them
keep food_category = other and are counted as non-food evidence in T5.
"""
from __future__ import annotations

from substance_matcher import tokenize

FOOD: dict[str, list[str]] = {
    "cereals": [
        "cereal", "cereals", "grain", "grains", "rice", "wheat", "maize", "corn", "barley", "oat", "oats", "rye",
        "sorghum", "millet", "flour", "bread", "pasta", "noodles", "biscuits", "breakfast cereals", "bran",
        "buckwheat", "quinoa", "semolina", "couscous", "bakery products", "cornflakes", "wheat grain", "brown rice",
        "polished rice", "rice grain", "cereal products", "cookies", "biscuit", "crackers", "cake", "cakes",
        "butter cookies", "pastry", "pastries", "wafers", "spelt", "triticale",
    ],
    "dairy": ["milk", "cow milk", "raw milk", "cheese", "yogurt", "yoghurt", "dairy", "dairy products", "cream", "butter",
              "milk powder", "whey", "kefir"],
    "meat": ["meat", "beef", "pork", "chicken", "poultry", "lamb", "mutton", "veal", "goat meat", "turkey", "liver",
             "kidney", "kidneys", "offal", "sausage", "sausages", "ham", "bacon", "meat products", "camel meat"],
    "fish_seafood": ["fish", "seafood", "shellfish", "tuna", "salmon", "sardine", "sardines", "mackerel", "cod", "trout",
                     "tilapia", "carp", "catfish", "shrimp", "shrimps", "prawn", "prawns", "crab", "crabs", "lobster",
                     "mussel", "mussels", "oyster", "oysters", "clam", "clams", "scallop", "scallops", "squid",
                     "octopus", "bivalve", "bivalves", "molluscs", "mollusks", "crustaceans", "anchovy", "herring",
                     "swordfish", "shark", "seaweed", "seaweeds", "algae", "fish products"],
    "eggs": ["egg", "eggs", "egg yolk", "egg white"],
    "fruit": ["fruit", "fruits", "apple", "apples", "orange", "oranges", "grape", "grapes", "banana", "bananas",
              "strawberry", "strawberries", "berries", "citrus", "peach", "peaches", "apricot", "apricots", "cherry",
              "cherries", "plum", "plums", "pear", "pears", "mango", "mangoes", "melon", "watermelon", "pineapple",
              "kiwi", "figs", "raisins", "dried fruit", "dried fruits", "lemon", "papaya", "guava",
              "blueberries", "raspberries", "pomegranate", "avocado",
              "grapefruit", "grapefruits", "mandarin", "mandarins", "tangerine", "tangerines", "lime", "limes",
              "lemons", "kumquat", "kumquats", "pomelo", "quince", "quinces", "loquat", "loquats", "medlar",
              "nectarine", "nectarines", "table grapes", "wine grapes", "raspberry", "blackberry", "blackberries",
              "dewberry", "dewberries", "blueberry", "cranberry", "cranberries", "currant", "currants",
              "gooseberry", "gooseberries", "melons", "watermelons", "persimmon", "lychee", "passion fruit",
              "table olives", "cane fruits", "pome fruits", "stone fruits", "citrus fruits"],
    "vegetables": ["vegetable", "vegetables", "lettuce", "spinach", "cabbage", "carrot", "carrots", "potato", "potatoes",
                   "onion", "onions", "tomato", "tomatoes", "cucumber", "cucumbers", "eggplant", "aubergine", "zucchini",
                   "broccoli", "cauliflower", "celery", "garlic", "leek", "radish", "beetroot", "pumpkin", "squash",
                   "kale", "leafy vegetables", "root vegetables", "mushroom", "mushrooms", "sweet pepper", "okra",
                   "cassava", "yam", "sweet potato", "asparagus", "artichoke", "chard", "parsley",
                   "sugar beet", "sugar beets", "sugar beet roots",
                   "courgette", "courgettes", "aubergines", "eggplants", "sweet peppers", "bell peppers",
                   "gherkin", "gherkins", "lettuces", "shallots", "spring onions", "leeks", "radishes", "celeriac",
                   "parsnip", "parsnips", "turnip", "turnips", "kohlrabi", "brussels sprouts", "head cabbage",
                   "chinese cabbage", "fennel", "endive", "endives", "witloof", "beetroots", "horseradish",
                   "sweet corn", "cucurbits", "brassica vegetables", "fruiting vegetables", "bulb vegetables"],
    "legumes": ["legume", "legumes", "pulses", "beans", "bean", "lentil", "lentils", "chickpea", "chickpeas", "peas",
                "soybean", "soybeans", "soya", "soy", "faba bean", "kidney beans", "green beans", "cowpea", "tofu"],
    "nuts_seeds": ["nut", "nuts", "peanut", "peanuts", "groundnut", "groundnuts", "almond", "almonds", "walnut",
                   "walnuts", "hazelnut", "hazelnuts", "pistachio", "pistachios", "cashew", "cashews", "sesame",
                   "seeds", "oilseeds", "sunflower seeds", "pumpkin seeds", "brazil nuts", "tree nuts", "peanut butter",
                   "rapeseed", "rapeseeds", "rape seed", "rape seeds", "canola", "linseed", "linseeds",
                   "poppy seeds", "mustard seeds", "cotton seed", "cotton seeds", "cottonseed"],
    "oils_fats": ["oil", "oils", "vegetable oil", "vegetable oils", "olive oil", "palm oil", "sunflower oil",
                  "fish oil", "margarine", "fats", "edible oil", "edible oils", "rapeseed oil", "soybean oil"],
    "sugar_confectionery": ["sugar", "honey", "candy", "candies", "confectionery", "jam", "syrup", "sweets"],
    "non_alcoholic_beverages": ["juice", "juices", "fruit juice", "fruit juices", "soft drink", "soft drinks",
                                "beverage", "beverages", "energy drinks", "soda"],
    "alcoholic_beverages": ["wine", "wines", "beer", "beers", "spirits", "liquor", "red wine", "white wine"],
    "coffee_tea_cocoa": ["coffee", "tea", "teas", "green tea", "black tea", "herbal tea", "cocoa", "chocolate",
                         "coffee beans", "cocoa beans"],
    "spices_herbs": ["spice", "spices", "herb", "herbs", "paprika", "chili", "chilli", "pepper", "black pepper",
                     "ginger", "turmeric", "cinnamon", "cumin", "nutmeg", "saffron", "curry", "oregano",
                     "chives", "dill", "basil", "mint", "thyme", "rosemary", "sage", "coriander", "tarragon",
                     "fresh herbs"],
    "infant_foods": ["infant formula", "infant formulae", "infant formulas", "baby food", "baby foods",
                     "infant food", "infant foods", "follow-on formula", "infant cereals"],
    "drinking_water": ["drinking water", "tap water", "bottled water", "mineral water"],
    "food_supplements": ["food supplement", "food supplements", "dietary supplement", "dietary supplements",
                         "supplements"],
    "composite_foods": ["composite foods", "ready meals", "fast food", "snacks", "sandwich", "pizza", "soup", "soups"],
    "total_diet": ["total diet", "total diet study", "duplicate diet", "food basket"],
    "animal_feed": ["feed", "feeds", "animal feed", "feedstuff", "feedstuffs", "fodder", "silage", "forage", "hay"],
    "food_contact_material": ["packaging", "food packaging", "food contact material", "food contact materials",
                              "cans", "cookware", "plastic bottles", "paper packaging"],
}

NON_FOOD = ["soil", "soils", "sediment", "sediments", "dust", "air", "urine", "groundwater", "ground water", "blood", "serum", "plasma", "hair",
            "nails", "wastewater", "surface water", "river water", "irrigation water", "sewage", "sludge",
            "breast milk", "human milk", "cord blood", "placenta", "tissue"]

POPULATION: dict[str, list[str]] = {
    "general_population": ["general population", "population", "consumers", "total population", "all ages"],
    "adults": ["adult", "adults", "men", "women", "males", "females", "male", "female"],
    "elderly": ["elderly", "older adults", "very elderly", "seniors"],
    "adolescents": ["adolescent", "adolescents", "teenagers", "teens"],
    "children": ["child", "children", "other children", "kids", "schoolchildren"],
    "toddlers": ["toddler", "toddlers"],
    "infants": ["infant", "infants", "babies", "newborns"],
    "pregnant_women": ["pregnant women", "pregnant"],
    "women_childbearing_age": ["women of childbearing age", "women of child-bearing age", "women of reproductive age"],
    "high_consumers": ["high consumers", "high consumer", "heavy consumers"],
    "occupational": ["workers", "farmers", "occupational"],
}


def _build(groups: dict[str, list[str]]) -> dict[tuple[str, ...], str]:
    out: dict[tuple[str, ...], str] = {}
    for cat, terms in groups.items():
        for t in terms:
            out.setdefault(tuple(x[3] for x in tokenize(t)), cat)
    return out


FOOD_INDEX = _build(FOOD)
FOOD_INDEX.update({tuple(x[3] for x in tokenize(t)): "other" for t in NON_FOOD})
NON_FOOD_KEYS = {tuple(x[3] for x in tokenize(t)) for t in NON_FOOD}
POP_INDEX = _build(POPULATION)
MAX_TERM = max(len(k) for k in list(FOOD_INDEX) + list(POP_INDEX))


def find_terms(text: str, index: dict[tuple[str, ...], str]) -> list[tuple[str, str, int, int]]:
    """(surface, category, start, end) for every lexicon term, longest match first."""
    toks = tokenize(text)
    folded = [t[3] for t in toks]
    out, i = [], 0
    while i < len(toks):
        for L in range(min(MAX_TERM, len(toks) - i), 0, -1):
            key = tuple(folded[i:i + L])
            if key in index:
                s, e = toks[i][0], toks[i + L - 1][1]
                out.append((text[s:e], index[key], s, e))
                i += L
                break
        else:
            i += 1
    return out


def is_non_food(surface: str) -> bool:
    return tuple(x[3] for x in tokenize(surface)) in NON_FOOD_KEYS
