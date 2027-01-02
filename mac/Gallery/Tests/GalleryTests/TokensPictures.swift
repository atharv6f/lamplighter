// Pictures of the design's tokens: every colour, every text style and its
// semibold, every icon at two sizes, the app's own icons with their light
// on, the lamp, and the four shadows. A change to a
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
    ("ntext2", Palette.ntext2), ("white", Palette.white), ("failLine", Palette.failLine),
    ("workHalo", Palette.workHalo), ("nowHalo", Palette.nowHalo),
    ("markedWords", Palette.markedWords), ("light", Palette.light),
    ("menuBarDot", Palette.menuBarDot),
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
    let view = whitePage {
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
    expectPicture(of: view, named: "Colours", in: "blocks")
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

/// The app's own icons as they are on their open page, and large, where a
/// fault in a drawing shows.
@Test @MainActor func theAppsOwnIconsLit() {
    let own: [Icon] = [
        .newChat, .jobs, .artifacts, .memory, .skills, .connections, .settings, .search, .folder,
        .needsYou, .document, .slides, .sheet, .webPage, .whiteboard,
    ]
    let view = whitePage {
        fourAcross(own.count) { index in
            HStack(spacing: 10) {
                IconView(own[index], isLit: true)
                IconView(own[index], size: .size24, isLit: true)
                label("\(own[index])")
            }
            .foregroundStyle(Palette.ink)
        }
    }
    expectPicture(of: view, named: "Icons, lit", in: "blocks")
}

/// The lamp in each state, at each size, and as the menu bar's picture on a
/// light bar and a dark one.
@Test @MainActor func theLamps() {
    let view = whitePage {
        ForEach(LampLook.allCases, id: \.self) { look in
            HStack(spacing: 24) {
                ForEach(LampSize.allCases, id: \.self) { LampMark(look, size: $0) }
                menuBarLamp(look, ink: Palette.ink, bar: Palette.fill)
                menuBarLamp(look, ink: Palette.white, bar: Palette.night)
                label("\(look)")
            }
        }
    }
    expectPicture(of: view, named: "Lamps", in: "blocks")
}

@MainActor private func menuBarLamp(_ look: LampLook, ink: Color, bar: Color) -> some View {
    Image(nsImage: MenuBarLamp.picture(of: look, scale: 2) ?? NSImage())
        .renderingMode(.template)
        .foregroundStyle(ink)
        .frame(width: 40, height: 24)
        .background(bar)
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
