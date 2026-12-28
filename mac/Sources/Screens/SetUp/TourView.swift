// The tour: the app's own pages with made-up things in them, dark but for a
// light on what the man speaks of and on its name in the side menu. Nothing on
// the page under the dark can be pressed, and nothing of it is kept.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Words

/// The tour's route: the stop it names.
enum TourPages {
    /// The route's view line.
    static let line = ViewLine(route: .tour) { route, _, context in
        guard case .tour(let stop) = route else { return AnyView(EmptyView()) }
        return AnyView(TourView(stop: stop, navigation: context.navigation))
    }

    /// The made-up things, read once. Nil only if the app lacks its own file;
    /// the tour then has its words and no page behind them.
    static let example: TourExample? = {
        guard
            let path = Bundle.module.path(
                forResource: "example", ofType: "json", inDirectory: "Tour"),
            let file = FileManager.default.contents(atPath: path)
        else { return nil }
        return try? TourExample(file)
    }()
}

/// One stop, over the made-up app.
private struct TourView: View {
    let stop: TourStop
    let navigation: Navigation
    @State private var app: TourApp?

    init(stop: TourStop, navigation: Navigation) {
        self.stop = stop
        self.navigation = navigation
        _app = State(initialValue: TourPages.example.map { TourApp($0) })
    }

    var body: some View {
        page
            .environment(\.isOnlyShown, true)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Palette.bg)
            .overlayPreferenceValue(TourSpotKey.self) { spots in
                GeometryReader { window in
                    TourLight(
                        side: spots[.sideRow].map { window[$0] },
                        page: spots[.page].map { window[$0] })
                }
            }
            .overlay(alignment: .bottomTrailing) { guide }
    }

    @ViewBuilder private var page: some View {
        if let app {
            ShellWindow(
                frame: app.frame(at: stop), showsDeveloper: false, startService: {},
                backToMine: nil, tryAgain: {}
            )
            .id(stop)
        } else {
            Palette.bg
        }
    }

    /// The man, and what he says of the page.
    private var guide: some View {
        HStack(alignment: .bottom, spacing: Space.inControl) {
            LamplighterView()
            Speech {
                VStack(alignment: .leading, spacing: Space.inCard) {
                    Phrase(stop.says, .tourSaid)
                    buttons
                }
            }
            .frame(width: 420)
            .fixedSize(horizontal: false, vertical: true)
            // His head is at the foot of the tail.
            .padding(.bottom, StreetSpace.overHead)
        }
        .padding(.trailing, Space.page)
        .padding(.bottom, Space.inCard)
    }

    private var buttons: some View {
        HStack(spacing: Space.related) {
            if let next = stop.next {
                StreetPress(TourWords.next, .main) { navigation.openTop(.tour(next)) }
                Button(SetUpWords.skip.text) { navigation.openTop(.home) }
                    .buttonStyle(.street(.plain))
                    .keyboardShortcut(.cancelAction)
            } else {
                StreetPress(TourWords.done, .main) { navigation.openTop(.home) }
            }
            Spacer()
            Phrase(stop.count, .spokenSmall)
        }
    }
}

/// The dark over the page, with a soft hole where the light falls.
private struct TourLight: View {
    /// The row in the side menu.
    let side: CGRect?
    /// What the man speaks of.
    let page: CGRect?

    var body: some View {
        Canvas { context, size in
            context.drawLayer { dark in
                dark.fill(
                    Path(CGRect(origin: .zero, size: size)), with: .color(StreetPalette.tourDark))
                dark.blendMode = .destinationOut
                if let side {
                    dark.fill(
                        Path(roundedRect: side, cornerRadius: Radius.control),
                        with: .color(Palette.ink))
                }
                if let lit { fill(lit, with: StreetPalette.tourHole, in: dark) }
            }
            if let lit { fill(lit, with: StreetPalette.tourLight, in: context) }
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    /// The oval of light: wide enough round what it is on, and never so large
    /// that nothing on the page stays dark.
    private var lit: CGRect? {
        guard let page else { return nil }
        let across = min(page.width / 2 + 110, 500)
        let down = min(max(page.height / 2 + 96, 150), 210)
        // Something taller than the light is lit from its top.
        let middle = min(page.midY, page.minY + down - 60)
        return CGRect(
            x: page.midX - across, y: middle - down, width: 2 * across, height: 2 * down)
    }

    private func fill(_ oval: CGRect, with light: Gradient, in context: GraphicsContext) {
        var place = context
        place.translateBy(x: oval.midX, y: oval.midY)
        place.scaleBy(x: 1, y: oval.height / oval.width)
        let reach = oval.width / 2
        place.fill(
            Path(ellipseIn: CGRect(x: -reach, y: -reach, width: 2 * reach, height: 2 * reach)),
            with: .radialGradient(light, center: .zero, startRadius: 0, endRadius: reach))
    }
}

/// What the tour lights on a page.
enum TourSpot: Hashable {
    /// The page's row in the side menu.
    case sideRow
    /// What the man speaks of.
    case page
}

/// Where the lit things are. The first of each counts.
struct TourSpotKey: PreferenceKey {
    static let defaultValue: [TourSpot: Anchor<CGRect>] = [:]

    static func reduce(
        value: inout [TourSpot: Anchor<CGRect>], nextValue: () -> [TourSpot: Anchor<CGRect>]
    ) {
        value.merge(nextValue()) { first, _ in first }
    }
}

extension View {
    /// Marks what the tour lights here. Outside the tour it does nothing.
    func tourSpot(_ spot: TourSpot, when isIt: Bool = true) -> some View {
        modifier(TourSpotMark(spot: spot, isIt: isIt))
    }
}

private struct TourSpotMark: ViewModifier {
    let spot: TourSpot
    let isIt: Bool
    @Environment(\.isOnlyShown) private var isOnlyShown

    func body(content: Content) -> some View {
        content.anchorPreference(key: TourSpotKey.self, value: .bounds) {
            isOnlyShown && isIt ? [spot: $0] : [:]
        }
    }
}

extension TextRole {
    /// What the man says on the tour.
    fileprivate static let tourSaid = TextRole(.spokenAfter, StreetPalette.ink, heading: true)
}
