// WeChef cookbook. All recipe data comes from book.json (written by build.py) as plain
// strings, so recipe text is never parsed as Typst markup.
#let data = json("book.json")

#let accent = rgb("#9a3412")
#let photo-height = 9cm

#set document(title: data.title)
#set page(paper: "a4", margin: (x: 2cm, top: 2cm, bottom: 2.4cm))
#set text(font: "PT Serif", lang: "fr", size: 10.5pt)
#set par(leading: 0.62em)

#show heading.where(level: 1): set text(28pt, fill: accent)
#show heading.where(level: 2): set text(20pt)
#show outline.entry.where(level: 1): it => {
  v(0.9em, weak: true)
  strong(it)
}

// Cover
#page(numbering: none)[
  #align(center + horizon)[
    #text(36pt, weight: "bold", fill: accent, data.title)
    #v(1.2em)
    #line(length: 30%, stroke: 0.6pt + accent)
    #v(1.2em)
    #text(14pt)[#data.count #if data.count == 1 [recette] else [recettes]]
    #v(0.4em)
    #text(11pt, fill: luma(90), data.date)
  ]
]

#set page(numbering: "1", footer: context align(center, text(9pt, fill: luma(90),
  counter(page).display())))

#outline(title: "Sommaire", depth: 2, indent: 1.2em)

#let meta-line(r) = {
  let parts = ()
  if r.servings != none { parts.push("Pour " + str(r.servings) + " pers.") }
  if r.prep_time_min != none { parts.push("Préparation " + str(r.prep_time_min) + " min") }
  if r.cook_time_min != none { parts.push("Cuisson " + str(r.cook_time_min) + " min") }
  if parts.len() > 0 { text(fill: luma(70), parts.join("  ·  ")) }
}

#let ingredient-line(i) = {
  let amount = (i.quantity, i.unit).filter(x => x != none).join(" ")
  if amount != none { strong(amount) + " " }
  i.name
}

#let recipe-page(r) = {
  pagebreak(weak: true)
  if r.photo != none {
    block(width: 100%, height: photo-height, clip: true, radius: 3pt,
      image(r.photo, width: 100%, height: 100%, fit: "cover"))
  } else {
    block(width: 100%, height: photo-height, radius: 3pt, fill: luma(238),
      align(center + horizon, text(13pt, fill: luma(130), style: "italic")[Pas de photo]))
  }
  v(0.8em)
  heading(level: 2, r.title)
  meta-line(r)
  if r.creator != none {
    linebreak()
    text(9.5pt, style: "italic", fill: luma(90))[Recette de #r.creator]
  }
  v(1em)
  grid(
    columns: (1fr, 1.9fr),
    column-gutter: 1.2cm,
    [
      #text(12pt, weight: "bold", fill: accent)[Ingrédients]
      #list(..r.ingredients.map(ingredient-line))
    ],
    [
      #text(12pt, weight: "bold", fill: accent)[Préparation]
      #enum(..r.steps)
    ],
  )
  if r.notes != "" {
    v(1em)
    text(12pt, weight: "bold", fill: accent)[Notes et conseils]
    // A string is shown as text, never parsed as markup: each typed line is a paragraph.
    for line in r.notes.split("\n").filter(line => line.trim() != "") {
      block(above: 0.6em, line)
    }
  }
}

#for chapter in data.chapters {
  page(footer: none)[
    #align(center + horizon, heading(level: 1, chapter.label))
  ]
  for r in chapter.recipes { recipe-page(r) }
}

// Read back by build.py: total pages and the page of each rendered recipe title.
#context [#metadata((
  pages: counter(page).final().first(),
  recipes: query(heading.where(level: 2)).map(h => (h.body.text, h.location().page())),
))<book-info>]
