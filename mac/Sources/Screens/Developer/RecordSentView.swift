// "What the model was sent at one step": the run and the call shown, then
// each part of the request as it was sent, the tools offered, what was cut
// before it, and the ways to the call before and after.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The run's trace in the viewer: the link, or why there is none now.
private struct RecordSentTraceView: View {
    let trace: RecordSentTrace
    let context: ScreenContext

    var body: some View {
        RowGroup(RecordSentWords.trace) {
            switch trace {
            case .link(let link):
                ListRow {
                    Text(verbatim: RecordSentWords.traceDetail.text)
                } trailing: {
                    TraceLink(state: link, context: context)
                }
            case .none(let why):
                ListRow {
                    MarkedTextView(why, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
                }
            }
        }
    }
}

/// What the model was sent.
struct RecordSentPage: View {
    let run: RunId
    let context: ScreenContext
    /// The call shown, once the owner moved from the first.
    @State private var picked: Int?

    var body: some View {
        let loader = context.source.loader
        let step = picked ?? firstStep
        let runParams = RunGetParams(run: run)
        let sentParams = RecordSentParams(run: run, step: step)
        let traceParams = RecordTraceParams(run: run)
        PlacePage(
            RecordSentWords.title,
            back: { DeveloperBack(navigation: context.navigation) }
        ) {
            Held({
                recordSentState(
                    step: step, run: loader.state(Calls.runGet, runParams),
                    sent: loader.state(Calls.recordSent, sentParams),
                    sessions: context.source.store.sessions, now: context.now(),
                    zone: context.zone)
            }) { state in
                RecordSentHead(state: state)
                DeveloperReadView(state.request) {
                    Task { await loader.tryAgain(Calls.recordSent, sentParams) }
                } content: { request in
                    RecordSentRequestView(request: request)
                }
                controls(state)
            }
            Held({
                recordSentTrace(
                    loader.state(Calls.recordTrace, traceParams),
                    settings: loader.state(Calls.settingsGet, SettingsGetParams()))
            }) { trace in
                if let trace {
                    RecordSentTraceView(trace: trace, context: context)
                }
            }
        }
        .holdingRead(Calls.runGet, runParams, in: loader)
        .holdingRead(Calls.recordSent, sentParams, in: loader)
        .holdingRead(Calls.recordTrace, traceParams, in: loader)
        .holdingRead(Calls.settingsGet, SettingsGetParams(), in: loader)
    }

    /// The call a picture names in its fixture, else the first.
    private var firstStep: Int {
        guard case .int(let step) = context.local["developer.sent_step"] else { return 1 }
        return step
    }

    private func controls(_ state: RecordSentState) -> some View {
        HStack(spacing: Space.blocks) {
            if let earlier = state.earlier {
                Button {
                    picked = earlier
                } label: {
                    Text(verbatim: ("\(RecordSentWords.step) \(earlier)" as AppWords).text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
            if let later = state.later {
                Button {
                    picked = later
                } label: {
                    Text(verbatim: ("\(RecordSentWords.step) \(later)" as AppWords).text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
            Spacer(minLength: 16)
            if case .loaded(let request) = state.request {
                Button {
                    copyForThisMacOnly(recordSentCopy(request), to: NSPasteboard.general)
                } label: {
                    Text(verbatim: RecordSentWords.copy.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
            let rerun = Route.rerun(run, step: state.step)
            if context.opens(rerun) {
                Button {
                    context.navigation.open(rerun)
                } label: {
                    Text(verbatim: RecordSentWords.askAgain.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
    }
}

/// The run and the call shown.
private struct RecordSentHead: View {
    let state: RecordSentState

    var body: some View {
        HStack(spacing: Space.related) {
            if let run = state.run {
                Phrase(RecordSentWords.theRun, .note)
                DeveloperRunNameView(name: run, role: .note)
            }
            Phrase(RecordSentWords.atStep + " \(state.step)", .note)
        }
    }
}

/// The request: who it went to, its parts, the tools offered and what was
/// cut before it.
private struct RecordSentRequestView: View {
    let request: RecordSentRequest

    var body: some View {
        RowList {
            ListRow {
                Text(verbatim: RecordSentWords.sentTo.text)
            } trailing: {
                HStack(spacing: Space.related) {
                    RecordTextView(request.model, role: .said)
                    Phrase(RecordSentWords.version, .said)
                    RecordTextView(request.config, role: .said)
                }
            }
            ForEach(Array(request.parts.enumerated()), id: \.offset) { _, part in
                RecordSentPartView(part: part)
            }
            if !request.tools.isEmpty {
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(RecordSentWords.tools, .itemTitle)
                    FlowRow(spacing: Space.blocks) {
                        ForEach(Array(request.tools.enumerated()), id: \.offset) { _, tool in
                            RecordTextView(tool, role: .note)
                        }
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(RecordSentWords.cut, .itemTitle)
                if request.removed.isEmpty {
                    Phrase(RecordSentWords.nothingCut, .note)
                }
                ForEach(Array(request.removed.enumerated()), id: \.offset) { _, line in
                    MarkedTextView(line, role: .note, outsideLabel: ShellWords.fromOutside)
                }
            }
        }
    }
}

/// One part: what it is, whether it was read from cache, and its text as
/// it was sent. Long fixed text opens only when asked.
private struct RecordSentPartView: View {
    let part: RecordSentPart
    @State private var shown = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack {
                Phrase(part.heading, .itemTitle)
                Spacer(minLength: 16)
                if part.cached {
                    Phrase(RecordSentWords.cached, .said)
                }
            }
            if part.startsHidden, !shown {
                TextLink(RecordSentWords.show) { shown = true }
            } else {
                WholeCode(
                    text: part.text, outsideLabel: ShellWords.fromOutside, wrapsAtFirst: true)
            }
        }
    }
}

/// The request's text as one copy: each part under its heading, each unseen
/// character spelled out as the page shows it.
@MainActor private func recordSentCopy(_ request: RecordSentRequest) -> String {
    request.parts.map { part in
        part.heading.text + "\n" + MarkedTextView.copy(of: part.text)
    }
    .joined(separator: "\n\n")
}

/// The page's words.
private enum RecordSentWords {
    static let title: AppWords = "What the model was sent"
    static let trace: AppWords = "Its trace"
    static let traceDetail: AppWords = "The whole run, step by step, in the trace viewer"
    static let theRun: AppWords = "The run"
    static let atStep: AppWords = "at model call"
    static let step: AppWords = "Model call"
    static let sentTo: AppWords = "Sent to"
    static let version: AppWords = "version"
    static let tools: AppWords = "Tools it was offered"
    static let cut: AppWords = "Cut from this request"
    static let nothingCut: AppWords = "Nothing was cut."
    static let cached: AppWords = "Read from cache"
    static let show: AppWords = "Show"
    static let copy: AppWords = "Copy this text"
    static let askAgain: AppWords = "Ask the model again"
}
