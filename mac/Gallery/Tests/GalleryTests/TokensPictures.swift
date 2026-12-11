// Pictures of the design's tokens: every colour, every text style the canvas
// uses most, every icon at two sizes, and the four shadows. A change to a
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
    ("lampHalo", Palette.lampHalo), ("lampNeedsHalo", Palette.lampNeedsHalo),
]

private let styles: [(String, TextStyle)] = [
    ("greeting", .greeting),
    ("pageTitle", .pageTitle),
    ("cardTitle", .cardTitle),
    ("drawerTitle", .drawerTitle),
    ("brand", .brand),
    ("ui 26 semibold 32 tight", .ui(.size26, .semibold, line: .line32, tracking: .tight)),
    ("ui 16 semibold 24", .ui(.size16, .semibold, line: .line24)),
    ("ui 15.5 regular 26", .ui(.size15Half, line: .line26)),
    ("ui 15 medium 23", .ui(.size15, .medium, line: .line23)),
    ("ui 14.5 medium 22", .ui(.size14Half, .medium, line: .line22)),
    ("ui 14 regular 22", .ui(.size14, line: .line22)),
    ("ui 13.5 regular 21", .ui(.size13Half, line: .line21)),
    ("ui 13 regular 20", .ui(.size13, line: .line20)),
    ("ui 12.5 regular 18", .ui(.size12Half, line: .line18)),
    ("ui 12 medium 18", .ui(.size12, .medium, line: .line18)),
    ("mono 15 medium 23", .mono(.size15, .medium, line: .line23)),
    ("mono 13.5 regular 21", .mono(.size13Half, line: .line21)),
    ("mono 13 regular 20", .mono(.size13, line: .line20)),
]

private let shadows: [(String, Shadow)] = [
    ("card", .card), ("picked", .picked), ("menu", .menu), ("drawer", .drawer),
]

/// The label under or beside a sample.
@MainActor private func label(_ text: String) -> some View {
    Text(text).textStyle(.mono(.size12, line: .line18)).foregroundStyle(Palette.ink3)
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
                RoundedRectangle(cornerRadius: Radius.r8)
                    .fill(colour)
                    .overlay(RoundedRectangle(cornerRadius: Radius.r8).stroke(Palette.line))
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

@Test @MainActor func theShadows() {
    let view = whitePage {
        HStack(spacing: 40) {
            ForEach(shadows.indices, id: \.self) { index in
                let (name, shadow) = shadows[index]
                VStack(spacing: 12) {
                    RoundedRectangle(cornerRadius: Radius.r18)
                        .fill(Palette.bg)
                        .overlay(RoundedRectangle(cornerRadius: Radius.r18).stroke(Palette.line))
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
