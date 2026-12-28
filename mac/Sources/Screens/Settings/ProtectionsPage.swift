// "How Lamplighter protects you", which is a few paragraphs of the app's own
// words, and "What this doesn't stop", the threat model's own list, read from
// the service.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "How Lamplighter protects you".
struct ProtectionsPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .settingsProtections) { _, _, context in
        AnyView(ProtectionsPage(context: context))
    }

    var body: some View {
        PlacePage(
            ProtectionsWords.title, width: .settings,
            back: { SettingsBack(page: .protections, navigation: context.navigation) }
        ) {
            VStack(alignment: .leading, spacing: Space.cards) {
                ForEach(ProtectionsWords.parts, id: \.title) { part in
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        Phrase(part.title, .itemTitle).accessibilityAddTraits(.isHeader)
                        Phrase(part.text, .settingName)
                    }
                }
            }
            if context.opens(.settings(.limits)) {
                TextLink(LimitsWords.title) { context.navigation.open(.settings(.limits)) }
            }
        }
    }
}

/// "What this doesn't stop": the threat model's own list, entry by entry.
struct LimitsPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .settingsLimits) { _, _, context in
        AnyView(LimitsPage(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        PlacePage(
            LimitsWords.title, width: .settings,
            back: { SettingsBack(page: .limits, navigation: context.navigation) }
        ) {
            switch limitsState(loader.state(Calls.protectionList, ProtectionListParams())) {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.protectionList, ProtectionListParams()) }
                }
            case .listed(let entries):
                SettingsGroup {
                    ForEach(entries.indices, id: \.self) { index in
                        // Plain text, not selectable: a selectable text
                        // reads to VoiceOver as a box that can be typed in.
                        MarkedTextView(
                            inRow: entries[index], role: .settingName,
                            outsideLabel: ShellWords.fromOutside)
                    }
                }
            }
        }
        .holdingRead(Calls.protectionList, ProtectionListParams(), in: loader)
    }
}
