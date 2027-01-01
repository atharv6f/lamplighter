// Pictures of the design's tokens: every colour, every text style and its
// semibold, every icon at two sizes, and the four shadows. A change to a
// token shows here first, in one picture, before it shows in every screen.

import Design
import SwiftUI
import Testing

private let colours: [(String, Color)] = [
    ("bg", Palette.bg), ("side", Palette.side), ("fill", Palette.fill),
    ("hover", Palette.hover), ("line", Palette.line), ("line2", Palette.line2),
    ("soft", Palette.soft), ("ink", Palette.ink), ("ink2", Palette.ink2),
    ("ink3", Palette.ink3), ("amber", Palette.amber), ("amberBg", Palette.amberBg),
    ("amberInk", Palette.amberInk), ("teal", Palette.teal), ("fail", Palette.fail),
    ("failBg", Palette.failBg), ("failInk", Palette.failInk), ("night", Palette.night),
    ("night2", Palette.night2), ("nline", Palette.nline), ("ntext", Palette.ntext),
    ("ntext2", Palette.ntext2), ("white", Palette.white), ("onStrong", Palette.onStrong),
    ("failLine", Palette.failLine),
    ("workHalo", Palette.workHalo), ("nowHalo", Palette.nowHalo),
    ("lampHalo", Palette.lampHalo), ("lampNeedsHalo", Palette.lampNeedsHalo),
]

private let styles: [(String, TextStyle)] = [
    ("greeting", .greeting),
    ("pageTitle", .pageTitle),
    ("brand", .brand),
    ("title", .title),
    ("heading", .heading),
    ("answer", .answer),
    ("answer semibold", .answer.semibold),
    ("reading", .reading),
    ("reading semibold", .reading.semibold),
    ("body", .body),
    ("body semibold", .body.semibold),
    ("small", .small),
    ("small semibold", .small.semibold),
    ("code", .code),
    ("body in mono", .body.inMono),
]

private let shadows: [(String, Shadow)] = [
    ("card", .card), ("picked", .picked), ("menu", .menu), ("drawer", .drawer),
]

/// The label under or beside a sample.
@MainActor private func label(_ text: String) -> some View {
    Text(text).textStyle(.small.inMono).foregroundStyle(Palette.ink3)
}

/// Samples in rows of four, each in a column 160 points wide.
@MainActor private func fourAcross<Sample: View>(
    _ count: Int, @ViewBuilder _ sample: @escaping (Int) -> Sample
) -> some View {
    Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 16) {
        ForEach(Array(stride(from: 0, to: count, by: 4)), id: \.self) { first in
            GridRow {
                ForEach(first..<min(first + 4, count), id: \.self) { index in
                    sample(index).frame(width: 160, alignment: .leading)
                }
            }
        }
    }
}

@Test @MainActor func theColours() {
    expectPicture(of: everyColour, named: "Colours", in: "blocks")
    expectPicture(of: everyColour, look: .darkAqua, named: "ColoursDark", in: "blocks")
}

@MainActor private var everyColour: some View {
    whitePage {
        fourAcross(colours.count) { index in
            let (name, colour) = colours[index]
            HStack(spacing: 10) {
                RoundedRectangle(cornerRadius: Radius.small)
                    .fill(colour)
                    .overlay(RoundedRectangle(cornerRadius: Radius.small).stroke(Palette.line))
                    .frame(width: 40, height: 40)
                label(name)
            }
        }
    }
}

@Test @MainActor func theTextStyles() {
    let view = whitePage {
        ForEach(styles.indices, id: \.self) { index in
            let (name, style) = styles[index]
            VStack(alignment: .leading, spacing: 2) {
                Text("Lamplighter keeps watch, 0123456789").textStyle(style)
                    .foregroundStyle(Palette.ink)
                label(name)
            }
        }
    }
    expectPicture(of: view, named: "TextStyles", in: "blocks")
}

@Test @MainActor func theIcons() {
    let view = whitePage {
        fourAcross(Icon.allCases.count) { index in
            let icon = Icon.allCases[index]
            HStack(spacing: 10) {
                IconView(icon)
                IconView(icon, size: .size13)
                label("\(icon)")
            }
            .foregroundStyle(Palette.ink)
        }
    }
    expectPicture(of: view, named: "Icons", in: "blocks")
}

@Test @MainActor func theShadows() {
    let view = whitePage {
        HStack(spacing: 40) {
            ForEach(shadows.indices, id: \.self) { index in
                let (name, shadow) = shadows[index]
                VStack(spacing: 12) {
                    RoundedRectangle(cornerRadius: Radius.card)
                        .fill(Palette.bg)
                        .overlay(RoundedRectangle(cornerRadius: Radius.card).stroke(Palette.line))
                        .frame(width: 120, height: 80)
                        .dropShadow(shadow)
                    label(name)
                }
            }
        }
        .padding(24)
    }
    expectPicture(of: view, named: "Shadows", in: "blocks")
}
