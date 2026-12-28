// The step that connects a first app: a sign on each of five lamps. A press
// opens the page that Connections opens for that app, and once the account is
// connected the owner is back here and its lamp is lit.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The step.
struct AppsStep: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let state = setUpAppsState(loader.state(Calls.connectorList, ConnectorListParams()))
        let isFirst = state.connected.isEmpty
        let lit = SetUpApp.allCases.indices.filter {
            state.connected.contains(SetUpApp.allCases[$0])
        }
        StreetStep(scene: .apps(lit: Set(lit))) {
            ForEach(Array(zip(SetUpApp.allCases, StreetScene.appPosts)), id: \.0) { app, post in
                AppSign(app: app, isConnected: state.connected.contains(app)) {
                    context.navigation.open(state.opens(app))
                }
                .onStreet(x: post - AppSign.width / 2, y: 446)
            }
            // He stands further on once an app is connected.
            SpeechOnStreet(at: CGPoint(x: 44, y: 56), tail: isFirst ? 34 : 170) {
                Phrase(state.says, .spoken)
            } buttons: {
                if isFirst {
                    StreetPress(SetUpWords.skip) { goOn() }
                } else {
                    StreetPress(SetUpWords.goOn, .main) { goOn() }
                }
            }
            Phrase(SetUpWords.asksFirst, .onStreet)
                .frame(width: StreetWindow.size.width)
                .onStreet(x: 0, y: StreetWindow.size.height - 40)
        }
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
    }

    private func goOn() { context.setUpWay.pass(.connectApps) }
}

/// An app's sign on its lamp's post.
private struct AppSign: View {
    let app: SetUpApp
    let isConnected: Bool
    let open: () -> Void

    static let width: CGFloat = 134

    var body: some View {
        if isConnected {
            face(icon: .check, ground: StreetPalette.light)
                .accessibilityElement(children: .combine)
                .accessibilityLabel(Text(verbatim: SetUpWords.isConnected(app).text))
        } else {
            Button(action: open) { face(icon: app.icon, ground: StreetPalette.speech) }
                .buttonStyle(.press(.mark(radius: StreetSpace.pressedSign)))
                .accessibilityLabel(Text(verbatim: SetUpWords.connect(app).text))
        }
    }

    private func face(icon: Icon, ground: Color) -> some View {
        HStack(spacing: Space.related) {
            IconView(icon, size: .size17).foregroundStyle(Palette.teal)
            Phrase(app.sign, .appSign)
        }
        .frame(width: Self.width, height: 50)
        .background(ground, in: RoundedRectangle(cornerRadius: StreetSpace.pressedSign))
        .contentShape(RoundedRectangle(cornerRadius: StreetSpace.pressedSign))
    }
}

extension SetUpApp {
    /// The icon on its sign.
    fileprivate var icon: Icon {
        switch self {
        case .gmail: .mail
        case .calendar: .calendar
        case .slack: .talk
        case .notion: .page
        case .github: .code
        }
    }
}

extension TextRole {
    /// The name on an app's sign.
    fileprivate static let appSign = TextRole(
        .streetSmall.semibold, StreetPalette.ink, oneLine: true)
}
