// Everything that was sent from this Mac, one by one, for the period and the
// kind picked.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Words

/// The page: the period and the kind picked, then each thing
/// that left, newest first, page by page.
struct PrivacyLeftPage: View {
    let context: ScreenContext
    @State private var period = PrivacyLeftPeriod.today
    @State private var kind: OutwardKind?

    /// The route's view line.
    static let line = ViewLine(route: .settingsPrivacyLeft) { _, _, context in
        AnyView(PrivacyLeftPage(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        let params = privacyLeftParams(period, kind: kind, now: context.now(), zone: context.zone)
        PlacePage(
            PrivacyLeftWords.title, width: .settings,
            back: { SettingsBack(page: .privacyLeft, navigation: context.navigation) }
        ) {
            HStack(spacing: Space.cards) {
                SettingsPicker(
                    shown: .words(PrivacyLeftWords.period[period] ?? ""),
                    choices: PrivacyLeftPeriod.allCases.map {
                        (value: $0, words: PrivacyLeftWords.period[$0] ?? "")
                    },
                    chosen: period
                ) { period = $0 }
                SettingsPicker(
                    shown: kind.map { PrivacyLeftWords.kind.shown($0) }
                        ?? .words(PrivacyLeftWords.everything),
                    choices: kindChoices,
                    chosen: kind
                ) { kind = $0 }
            }
            PrivacyLeftList(
                state: privacyLeftState(
                    loader.list(Calls.privacyLeft, params), sessions: context.source.store.sessions,
                    zone: context.zone),
                readMore: { Task { await loader.readMore(Calls.privacyLeft, params) } },
                tryAgain: { Task { await loader.tryAgain(Calls.privacyLeft, params) } })
        }
        .holdingList(Calls.privacyLeft, params, in: loader)
    }

    /// "Everything", then each way out this app has words for.
    private var kindChoices: [(value: OutwardKind?, words: AppWords)] {
        let kinds = OutwardKind.known.compactMap {
            kind -> (value: OutwardKind?, words: AppWords)? in
            guard case .words(let words) = PrivacyLeftWords.kind.shown(kind) else { return nil }
            return (kind, words)
        }
        return [(nil, PrivacyLeftWords.everything)] + kinds
    }
}

/// The rows, and the control that reads the next page.
private struct PrivacyLeftList: View {
    let state: PrivacyLeftState
    let readMore: @MainActor () -> Void
    let tryAgain: @MainActor () -> Void

    var body: some View {
        switch state {
        case .loading: EmptyView()
        case .couldNotRead: SettingsNotRead(tryAgain: tryAgain)
        case .listed(let rows, let more):
            if rows.isEmpty {
                Phrase(PrivacyLeftWords.nothing, .note)
            }
            RowList {
                ForEach(rows.indices, id: \.self) { index in
                    PrivacyLeftRowView(row: rows[index])
                }
            }
            switch more {
            case .ready: TextLink(PrivacyLeftWords.more) { readMore() }
            case .failed: SettingsNotRead(tryAgain: readMore)
            case .loading, .end: EmptyView()
            }
        }
    }
}

/// One thing that left: when, how many and how, where to, the chat, and
/// the rule that allowed it.
private struct PrivacyLeftRowView: View {
    let row: PrivacyLeftRow

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
            Phrase(row.time, .note)
                .monospacedDigit()
                .fixedSize()
                .frame(width: 96, alignment: .leading)
            VStack(alignment: .leading, spacing: Space.inControl) {
                SettingsShown(row.what, role: .settingName)
                pair(PrivacyLeftWords.to, row.to, role: .note)
                if let chat = row.chat {
                    pair(PrivacyLeftWords.chat, chat, role: .note)
                }
                if let rule = row.rule {
                    pair(PrivacyLeftWords.allowedBy, rule, role: .note)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func pair(_ name: AppWords, _ text: RecordText, role: TextRole) -> some View {
        HStack(spacing: Space.inControl) {
            Phrase(name, role)
            SettingsRecord(text, role: role)
        }
    }
}
