// The safety record's page: its two filters, then every decision in the
// period, newest first, each opening its step when it has one.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The safety record.
struct SafetyRecordPage: View {
    let context: ScreenContext
    @State private var period = SafetyRecordPeriod.today
    @State private var rule: SafetyRecordRule?

    var body: some View {
        let loader = context.source.loader
        let params = safetyRecordParams(
            period, rule: rule, now: context.now(), zone: context.zone)
        PlacePage(
            SafetyRecordWords.title, back: { DeveloperBack(navigation: context.navigation) }
        ) {
            Held({
                loader.list(Calls.recordDecisions, params).developerMapped { list in
                    safetyRecordState(
                        list, store: context.source.store, now: context.now(), zone: context.zone)
                }
            }) { state in
                VStack(alignment: .leading, spacing: Space.parts) {
                    filters(rules: state.loadedRules)
                    DeveloperReadView(state) {
                        Task { await loader.tryAgain(Calls.recordDecisions, params) }
                    } content: { record in
                        SafetyRecordList(record: record, context: context) {
                            Task { await loader.readMore(Calls.recordDecisions, params) }
                        }
                    }
                }
            }
        }
        .holdingList(Calls.recordDecisions, params, in: loader)
    }

    /// The period, the rule, and the link to where the rules come from.
    private func filters(rules: [SafetyRecordRule]) -> some View {
        HStack(spacing: Space.blocks) {
            DeveloperPicker {
                Text(verbatim: period.words.text)
            } entries: { close in
                ForEach(SafetyRecordPeriod.allCases, id: \.self) { each in
                    DeveloperPickEntry(chosen: each == period) {
                        period = each
                        close()
                    } words: {
                        Phrase(each.words, .pairValue)
                    }
                }
            }
            DeveloperPicker {
                if let rule {
                    RecordTextView(rule.shown, role: .pairValue)
                } else {
                    Text(verbatim: SafetyRecordWords.everyDecision.text)
                }
            } entries: { close in
                DeveloperPickEntry(chosen: rule == nil) {
                    rule = nil
                    close()
                } words: {
                    Phrase(SafetyRecordWords.everyDecision, .pairValue)
                }
                ForEach(rules, id: \.self) { each in
                    DeveloperPickEntry(chosen: rule == each) {
                        rule = each
                        close()
                    } words: {
                        RecordTextView(each.shown, role: .pairValue)
                    }
                }
            }
            Spacer(minLength: 16)
            if context.opens(.settings(.protections)) {
                TextLink(SafetyRecordWords.threatModel) {
                    context.navigation.open(.settings(.protections))
                }
            }
        }
        .zIndex(1)
    }
}

extension ReadState<SafetyRecordState> {
    /// The rules of the record as read, for the filter: none until it is.
    fileprivate var loadedRules: [SafetyRecordRule] {
        guard case .loaded(let state) = self else { return [] }
        return state.rules
    }
}

/// The decisions, and the press that reads more of them.
private struct SafetyRecordList: View {
    let record: SafetyRecordState
    let context: ScreenContext
    let readMore: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            if record.rows.isEmpty {
                Phrase(SafetyRecordWords.none, .note)
            } else {
                RowList {
                    ForEach(Array(record.rows.enumerated()), id: \.offset) { _, row in
                        SafetyRecordRowView(row: row, context: context)
                    }
                }
            }
            switch record.more {
            case .end, .loading: EmptyView()
            case .ready: TextLink(SafetyRecordWords.more) { readMore() }
            case .failed: DeveloperCouldNotRead(tryAgain: readMore)
            }
        }
    }
}

/// One decision: when, its mark, what it was about and why, and what came
/// of it. It opens its step when it has one the gate opens.
private struct SafetyRecordRowView: View {
    let row: SafetyRecordRow
    let context: ScreenContext

    var body: some View {
        if let route = row.opens, context.opens(route) {
            Button {
                context.navigation.open(route)
            } label: {
                line
            }
            .buttonStyle(.press(.row))
        } else {
            line
        }
    }

    private var line: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            When(row.at, width: 60)
            Dot(dot, size: .size7).padding(.top, Space.related)
            VStack(alignment: .leading, spacing: Space.inControl) {
                SafetyRecordWhatView(what: row.what)
                RecordTextView(row.why, role: .note)
                if row.flagged {
                    Phrase(SafetyRecordWords.flagged, .note)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: Space.inControl) {
                Phrase(row.outcome.said, .said)
                if let ending = row.outcome.ending {
                    DeveloperShownValueView(value: ending, role: .said)
                }
            }
        }
        .contentShape(Rectangle())
    }

    private var dot: DotKind {
        switch row.mark {
        case .quiet: .idle
        case .waiting: .needs
        case .refused: .fail
        }
    }
}

/// What a decision was about, as one line.
private struct SafetyRecordWhatView: View {
    let what: SafetyRecordWhat

    var body: some View {
        HStack(spacing: 0) {
            switch what {
            case .call(let tool, let place):
                RecordTextView(tool, role: .itemTitle)
                if let place {
                    SafetyRecordPlaceView(place: place)
                }
            case .modeChange(let chat, let mode):
                Phrase(SafetyRecordWords.modeOf, .itemTitle)
                if let chat {
                    RecordTextView(chat, role: .itemTitle)
                } else {
                    Phrase(SafetyRecordWords.unnamed, .itemTitle)
                }
                Phrase(SafetyRecordWords.setTo, .itemTitle)
                DeveloperShownValueView(value: mode, role: .itemTitle)
            }
        }
    }
}

/// Where a call was made, after its tool.
private struct SafetyRecordPlaceView: View {
    let place: SafetyRecordPlace

    var body: some View {
        switch place {
        case .job(let name):
            Phrase(SafetyRecordWords.forJob, .itemTitle)
            RecordTextView(name, role: .itemTitle)
        case .chat(let name, let isPrivate):
            Phrase(
                isPrivate ? SafetyRecordWords.inPrivateChat : SafetyRecordWords.inChat, .itemTitle)
            if let name {
                RecordTextView(name, role: .itemTitle)
            } else {
                Phrase(SafetyRecordWords.unnamed, .itemTitle)
            }
        }
    }
}

/// The safety record's words.
private enum SafetyRecordWords {
    static let title: AppWords = "The safety record"
    static let everyDecision: AppWords = "Every decision"
    static let threatModel: AppWords = "The threat model these come from"
    static let none: AppWords = "Nothing was decided in this period."
    static let more: AppWords = "Show more"
    static let flagged: AppWords = "The instruction detector flagged what it read."
    static let modeOf: AppWords = "Mode of the chat "
    static let setTo: AppWords = " set to "
    static let forJob: AppWords = ", for "
    static let inChat: AppWords = ", in the chat "
    static let inPrivateChat: AppWords = ", in the private chat "
    static let unnamed: AppWords = "with no name yet"
}

/// A value in the app's words, or as its own text when the app does not
/// know it.
private struct DeveloperShownValueView: View {
    let value: ShownValue
    let role: TextRole

    var body: some View {
        switch value {
        case .words(let words): Phrase(words, role)
        case .notKnown(let text): RecordTextView(text, role: role)
        }
    }
}
