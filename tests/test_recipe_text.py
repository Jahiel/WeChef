import pytest

from wechef.models import Category, Ingredient, TextRecipe
from wechef.recipe_text import chapter_of, ground, parse_recipe

# Captions written for the tests, in the shapes TikTok creators use.
TART = """Tarte fine aux pommes 🍏
Pour 6 personnes
Ingrédients :
- 1 pâte feuilletée
- 4 pommes
- 30 g de beurre
- 2 c. à soupe de sucre
- ½ citron
Préparation :
1. Préchauffer le four à 200°C.
2. Éplucher les pommes et les couper en fines lamelles.
3. Disposer les pommes sur la pâte, parsemer de beurre et de sucre.
4. Enfourner 25 min.
Astuce : un filet de miel à la sortie du four.
Abonne-toi pour plus de recettes !
Recette du jour sur le site.
#recette #tarte #dessert #fyp"""


def _ingredients(text: str) -> list[tuple[str, str | None, str | None]]:
    draft = parse_recipe(text.splitlines())
    return [(i.name, i.quantity, i.unit) for i in draft.ingredients]


def test_caption_with_lists_gives_every_field_it_states():
    draft = parse_recipe(TART.splitlines(), ["recette", "tarte", "dessert", "fyp"])

    assert draft.title == "Tarte fine aux pommes"
    assert draft.servings == 6
    assert [(i.name, i.quantity, i.unit) for i in draft.ingredients] == [
        ("pâte feuilletée", "1", None),
        ("pommes", "4", None),
        ("beurre", "30", "g"),
        ("sucre", "2", "c. à soupe"),
        ("citron", "0.5", None),
    ]
    assert draft.steps == [
        "Préchauffer le four à 200°C.",
        "Éplucher les pommes et les couper en fines lamelles.",
        "Disposer les pommes sur la pâte, parsemer de beurre et de sucre.",
        "Enfourner 25 min.",
    ]
    assert draft.notes == "un filet de miel à la sortie du four."
    assert draft.tags == ["tarte", "dessert"]  # generic hashtags dropped


def test_nothing_is_guessed():
    draft = parse_recipe(["Le meilleur restaurant de Lyon, foncez !", "#food #lyon"])
    assert draft.title == "Le meilleur restaurant de Lyon"
    assert draft.ingredients == [] and draft.steps == []
    assert (draft.servings, draft.prep_time_min, draft.cook_time_min) == (None, None, None)
    assert draft.notes == ""


def test_name_then_quantity_and_ranges_are_copied_as_written():
    caption = "Crêpes\nIngrédients\nFarine : 250 g\nLait : 20/25 cl\nŒufs : 2 à 3\nSel : 1 pincée"
    assert _ingredients(caption) == [
        ("Farine", "250", "g"),
        ("Lait", "20-25", "cl"),  # a range, not a fraction
        ("Œufs", "2-3", None),
        ("Sel", "1", "pincée"),
    ]


def test_inline_instructions_and_a_repeat_in_english_are_handled():
    caption = """Cookies au chocolat
Ingrédients :
- 125 g de beurre mou
- 1 œuf
Instructions : Mélanger le beurre et le sucre. Ajouter l'œuf puis la farine. Cuire 10 min.
🇬🇧 English version:
- 125 g butter"""
    draft = parse_recipe(caption.splitlines())
    assert [i.name for i in draft.ingredients] == ["beurre mou", "œuf"]
    assert draft.steps == [
        "Mélanger le beurre et le sucre.",
        "Ajouter l'œuf puis la farine.",
        "Cuire 10 min.",
    ]


def test_times_are_read_only_when_labelled():
    draft = parse_recipe(["Gratin", "Préparation : 15 min", "Cuisson : 1h30", "Laisser 2 h."])
    assert (draft.prep_time_min, draft.cook_time_min) == (15, 90)
    assert "Cuisson : 1h30" in draft.notes  # the cooking line is kept for the owner


def test_metric_amount_in_parentheses_wins_over_cups():
    assert _ingredients("Pancakes\nIngredients\n- 1 cup (250 g) flour") == [("flour", "250", "g")]


def test_a_long_remark_moves_to_the_notes():
    caption = "Fondant\nIngrédients\n- 200 g de chocolat noir (j'utilise du 70 % pour plus de goût)"
    draft = parse_recipe(caption.splitlines())
    assert [(i.name, i.quantity) for i in draft.ingredients] == [("chocolat noir", "200")]
    assert draft.notes == "chocolat noir : j'utilise du 70 % pour plus de goût"


def test_section_names_and_short_lists_are_not_ingredients():
    caption = """Tarte
Pour la pâte :
- 200 g de farine
LA GARNITURE
- 3 pommes
- Sel, poivre"""
    assert _ingredients(caption) == [
        ("farine", "200", "g"),
        ("pommes", "3", None),
        ("Sel", None, None),
        ("poivre", None, None),
    ]


def test_bullets_read_by_ocr_as_dots_are_bullets():
    caption = "Crêpes\nIngrédients\n· 250 g de farine\n. 4 œufs\n. 50 cl de lait"
    assert _ingredients(caption) == [
        ("farine", "250", "g"),
        ("œufs", "4", None),
        ("lait", "50", "cl"),
    ]


def test_capital_first_line_is_a_title_not_a_section():
    assert parse_recipe(["CHIPS DE CREVETTES", "Ingrédients", "- 200 g de crevettes"]).title == (
        "Chips de crevettes"
    )


def test_calls_to_action_end_the_recipe():
    caption = "Soupe\n- 1 poireau\nAbonne-toi !\n- un peu d'amour\nEt partage la recette"
    assert _ingredients(caption) == [("poireau", "1", None)]


def test_servings_ignore_quantities():
    assert parse_recipe(["Sauce", "pour 2 litres de bouillon"]).servings is None
    assert parse_recipe(["Verrines", "pour 6 verrines"]).servings == 6
    assert parse_recipe(["Buffet", "pour 150 personnes"]).servings is None  # model caps at 100


def test_lines_with_breaks_are_split():
    assert parse_recipe(["Salade\nIngrédients\n- 1 concombre"]).ingredients == [
        Ingredient(name="concombre", quantity="1")
    ]


@pytest.mark.parametrize(
    ("title", "tags", "chapter"),
    [
        ("Tiramisu express", [], Category.dessert),
        ("Crêpes fines", [], Category.dessert),  # plural title
        ("Bouchées croustillantes", ["apero"], Category.aperitif),
        ("Pesto de basilic", ["pates"], Category.base),
        ("Poulet rôti", ["dimanche"], None),
    ],
)
def test_chapter_from_keywords(title, tags, chapter):
    assert chapter_of(title, tags) == chapter


SOURCE = "Il faut deux œufs, 200 g de farine et ½ litre de lait. Cuire 3 min de chaque côté."


def test_ground_keeps_what_the_source_supports():
    answer = TextRecipe(
        title="Crêpes",
        ingredients=[
            Ingredient(name="œufs", quantity="2"),  # "deux" in the source
            Ingredient(name="farine", quantity="200", unit="g"),
            Ingredient(name="lait", quantity="0.5", unit="l"),  # "½"
        ],
        steps=["Mélanger.", "Cuire 3 min de chaque côté."],
        notes="Se garde au frais.",
    )
    draft, changed = ground(answer, SOURCE, check_names=True)
    assert changed == 0
    assert draft.ingredients == answer.ingredients and draft.steps == answer.steps
    assert (draft.title, draft.notes) == ("Crêpes", "Se garde au frais.")


def test_ground_drops_what_the_source_does_not_say():
    answer = TextRecipe(
        title="Crêpes",
        ingredients=[
            Ingredient(name="farine", quantity="250", unit="g"),  # 250 is invented
            Ingredient(name="sucre vanillé", quantity="1", unit="sachet"),  # never named
        ],
        steps=["Cuire 3 min de chaque côté.", "Laisser reposer 30 min."],  # 30 is invented
        notes="Servir avec du sucre.\nSe garde 48 h.",
    )
    draft, changed = ground(answer, SOURCE, check_names=True)
    assert draft.ingredients == [Ingredient(name="farine")]  # kept, its quantity cleared
    assert draft.steps == ["Cuire 3 min de chaque côté."]
    assert draft.notes == "Servir avec du sucre."
    assert changed == 4


def test_ground_keeps_translated_names_when_names_are_not_checked():
    answer = TextRecipe(ingredients=[Ingredient(name="beurre", quantity="200", unit="g")])
    draft, changed = ground(answer, "200 g butter", check_names=False)
    assert (draft.ingredients, changed) == (answer.ingredients, 0)
