// The privacy page and "What left this Mac". The page sums what left today
// from the record, says whether all work is kept on this Mac and opens its
// own page for the switch, and leads to secrets and the protections. The
// list shows what left one by one for the period and the kind picked.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Words

/// The privacy page.
struct SetPrivacyPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .settingsPrivacy) { _, _, context in
        AnyView(SetPrivacyPage(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        let today = privacyLeftParams(.today, kind: nil, now: context.now(), zone: context.zone)
        let state = setPrivacyState(
            SetPrivacyInputs(
                today: loader.list(Calls.privacyLeft, today),
                keepHere: loader.state(Calls.privacyKeepHere, PrivacyKeepHereParams()),
                zone: context.zone, leftOpens: context.opens(.settings(.privacyLeft)),
                secretsOpens: context.opens(.settings(.secrets)),
                protectionsOpens: context.opens(.settings(.protections))))
        PlacePage(SetPrivacyWords.title) {
            SettingsGroup(SetPrivacyWords.leaves) {
                todayRow(state)
                keepHereRow(state.keepHere)
            }
            SettingsGroup(SetPrivacyWords.yourData) {
                SettingsRow(
                    title: { Phrase(SetPrivacyWords.saved, .itemTitle) },
                    detail: { Phrase(SetPrivacyWords.savedDetail, .itemDetail) })
                row(
                    SetPrivacyWords.secrets, detail: SetPrivacyWords.secretsDetail,
                    opens: state.secretsOpens ? .settings(.secrets) : nil)
            }
            SettingsGroup(SetPrivacyWords.protection) {
                row(
                    SetPrivacyWords.protected, detail: SetPrivacyWords.protectedDetail,
                    opens: state.protectionsOpens ? .settings(.protections) : nil)
            }
        }
        .holdingList(Calls.privacyLeft, today, in: loader)
        .holdingRead(Calls.privacyKeepHere, PrivacyKeepHereParams(), in: loader)
    }

    /// "Today", which opens the list when the gate opens it.
    @ViewBuilder private func todayRow(_ state: SetPrivacyState) -> some View {
        let detail: AppWords? =
            switch state.today {
            case .loading: nil
            case .couldNotRead: ReadWords.couldNotRead
            case .summed(let sum): sum
            }
        if state.leftOpens {
            SettingsLinkRow(
                title: { Phrase(SetPrivacyWords.today, .itemTitle) },
                detail: { if let detail { Phrase(detail, .itemDetail) } },
                action: { context.navigation.open(.settings(.privacyLeft)) })
        } else {
            SettingsRow(
                title: { Phrase(SetPrivacyWords.today, .itemTitle) },
                detail: { if let detail { Phrase(detail, .itemDetail) } })
        }
    }

    /// "Keep all work on this Mac": what it is now, and its own page, where
    /// the switch and the held work are.
    @ViewBuilder private func keepHereRow(_ keepHere: SetPrivacyKeepHere) -> some View {
        let (value, detail): (AppWords?, AppWords?) =
            switch keepHere {
            case .loading: (nil, nil)
            case .couldNotRead: (nil, ReadWords.couldNotRead)
            case .off: (SetPrivacyWords.off, SetPrivacyWords.keepHereOff)
            case .on(let since, let held):
                (SetPrivacyWords.on, SetPrivacyWords.keepHereOn(since: since, held: held))
            }
        if context.opens(.keepHere) {
            SettingsLinkRow(
                title: { Phrase(SetPrivacyWords.keepHere, .itemTitle) },
                detail: { if let detail { Phrase(detail, .itemDetail) } },
                control: { if let value { Phrase(value, .said) } },
                action: { context.navigation.open(.keepHere) })
        } else {
            SettingsRow(
                title: { Phrase(SetPrivacyWords.keepHere, .itemTitle) },
                detail: { if let detail { Phrase(detail, .itemDetail) } },
                control: { if let value { Phrase(value, .said) } })
        }
    }

    /// A row that opens a page when the gate opens it.
    @ViewBuilder private func row(_ title: AppWords, detail: AppWords, opens route: Route?)
        -> some View
    {
        if let route {
            SettingsLinkRow(
                title: { Phrase(title, .itemTitle) },
                detail: { Phrase(detail, .itemDetail) },
                action: { context.navigation.open(route) })
        } else {
            SettingsRow(
                title: { Phrase(title, .itemTitle) }, detail: { Phrase(detail, .itemDetail) })
        }
    }
}

/// "What left this Mac": the period and the kind picked, then each thing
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
            PrivacyLeftWords.title,
            back: { SettingsBack(page: .privacyLeft, navigation: context.navigation) }
        ) {
            HStack(spacing: Space.blocks) {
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
            .zIndex(1)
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
        HStack(alignment: .top, spacing: Space.inCard) {
            When(row.time)
            VStack(alignment: .leading, spacing: Space.inControl) {
                SettingsShown(row.what, role: .itemTitle)
                pair(PrivacyLeftWords.to, row.to, role: .itemDetail)
                if let chat = row.chat {
                    pair(PrivacyLeftWords.chat, chat, role: .itemDetail)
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
            RecordTextView(text, role: role)
        }
    }
}
