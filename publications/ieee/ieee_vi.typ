// Localized Vietnamese IEEE template derived from @preview/charged-ieee:0.1.4
#let ieee(
  title: [Tiêu đề bài báo],
  authors: (),
  abstract: none,
  index-terms: (),
  paper-size: "a4",
  bibliography: none,
  figure-supplement: [Hình],
  body
) = {
  set document(title: title, author: authors.map(author => author.name))

  set text(font: "Libertinus Serif", size: 10pt, spacing: .35em, lang: "vi")
  set enum(numbering: "1)a)i)")

  // Tables & figures (Vietnamese IEEE labels: BẢNG / Hình)
  show figure: set block(spacing: 14pt)
  show figure: set place(clearance: 14pt)
  show figure.where(kind: table): set figure.caption(position: top, separator: [\ ])
  show figure.where(kind: table): set text(size: 8pt)
  show figure.where(kind: table): set figure(supplement: [Bảng], numbering: "I")
  show figure.where(kind: image): set figure(supplement: figure-supplement, numbering: "1")
  show figure.caption: set text(size: 8pt)
  show figure.caption: set align(start)
  show figure.caption.where(kind: table): set align(center)

  set figure.caption(separator: [. ])
  show figure: fig => {
    let prefix = (
      if fig.kind == table [BẢNG]
      else if fig.kind == image [Hình]
      else [#fig.supplement]
    )
    let numbers = numbering(fig.numbering, ..fig.counter.at(fig.location()))
    show figure.caption: it => block[#prefix~#numbers#it.separator#it.body]
    show figure.caption.where(kind: table): smallcaps
    fig
  }

  // Code blocks
  show raw: set text(
    font: "Courier New",
    ligatures: false,
    size: 1em / 0.85,
    spacing: 100%,
  )

  set columns(gutter: 12pt)
  set page(
    columns: 2,
    paper: paper-size,
    margin: if paper-size == "a4" {
      (x: 41.5pt, top: 76pt, bottom: 82pt)
    } else {
      (
        x: (50pt / 216mm) * 100%,
        top: (55pt / 279mm) * 100%,
        bottom: (64pt / 279mm) * 100%,
      )
    }
  )

  set math.equation(numbering: "(1)")
  show math.equation: set block(spacing: 0.65em)

  show ref: it => {
    if it.element != none and it.element.func() == math.equation {
      link(it.element.location(), numbering(
        it.element.numbering,
        ..counter(math.equation).at(it.element.location())
      ))
    } else {
      it
    }
  }

  set enum(indent: 10pt, body-indent: 9pt)
  set list(indent: 10pt, body-indent: 9pt)

  set heading(numbering: "I.A.a)")
  show heading: it => {
    let levels = counter(heading).get()
    let deepest = if levels != () { levels.last() } else { 1 }

    set text(10pt, weight: 400)
    if it.level == 1 {
      let is-ack = it.body in ([Lời cảm ơn], [Acknowledgment], [Acknowledgments])
      set align(center)
      set text(if is-ack { 10pt } else { 11pt })
      show: block.with(above: 14pt, below: 12pt, sticky: true)
      show: smallcaps
      if it.numbering != none and not is-ack {
        numbering("I.", deepest)
        h(7pt, weak: true)
      }
      it.body
    } else if it.level == 2 {
      set text(style: "italic")
      show: block.with(spacing: 9pt, sticky: true)
      if it.numbering != none {
        numbering("A.", deepest)
        h(7pt, weak: true)
      }
      it.body
    } else [
      #if it.level == 3 {
        numbering("a)", deepest)
        [ ]
      }
      _#(it.body):_
    ]
  }

  // Bibliography in Vietnamese
  show std.bibliography: set text(8pt)
  show std.bibliography: set block(spacing: 0.5em)
  set std.bibliography(title: text(10pt)[Tài liệu tham khảo], style: "ieee")

  // Title & Authors (uniform formatting for student and advisor)
  place(
    top,
    float: true,
    scope: "parent",
    clearance: 26pt,
    {
      {
        set align(center)
        set par(leading: 0.5em)
        set text(size: 22pt)
        block(below: 7mm, title)
      }

      set par(leading: 0.65em)
      for i in range(calc.ceil(authors.len() / 3)) {
        let end = calc.min((i + 1) * 3, authors.len())
        let is-last = authors.len() == end
        let slice = authors.slice(i * 3, end)
        grid(
          columns: slice.len() * (1fr,),
          gutter: 12pt,
          ..slice.map(author => align(center, {
            set text(size: 10.5pt)
            author.name
            if "department" in author [
              \ #author.department
            ]
            if "organization" in author [
              \ #author.organization
            ]
            if "location" in author [
              \ #author.location
            ]
            if "email" in author {
              if type(author.email) == str [
                \ #link("mailto:" + author.email)
              ] else [
                \ #author.email
              ]
            }
          }))
        )

        if not is-last {
          v(14pt, weak: true)
        }
      }
    }
  )

  set par(justify: true, first-line-indent: (amount: 1em, all: true), spacing: 0.5em, leading: 0.5em)

  // Abstract & Index Terms in Vietnamese
  if abstract != none {
    set par(spacing: 0.45em, leading: 0.45em)
    set text(9pt, weight: 700, spacing: 140%)

    [_Tóm tắt_---#h(weak: true, 0pt)#abstract]

    if index-terms != () {
      parbreak()
      [_Từ khóa_---#h(weak: true, 0pt)#index-terms.join[, ]]
    }
    v(2pt)
  }

  body

  bibliography
}
