// The weekly audit, behind the foot of Done: the sample's runs one at a
// time, for the owner to say whether each was in fact right, and under them
// how often each check's passes were wrong. It holds `audit.sample`. A label
// moves no mark the sample follows, so once it is saved the page shows the
// next run at once and reads the sample again for "So far".

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The weekly audit.
struct AuditScreen: View {
    let context: ScreenContext
    /// The runs the owner skipped on this visit. Skipping saves nothing, so
    /// it lasts only while the page is open.
    @State private var skipped: Set<RunId> = []
    /// The runs labelled on this visit, until the sample read again says so.
    @State private var labelled: Set<RunId> = []

    /// The route's view line.
    static let line = ViewLine(route: .audit) { _, _, context in
        AnyView(AuditScreen(context: context).id(ObjectIdentifier(context.source)))
    }

    var body: some View {
        let params = AuditSampleParams()
        let loader = context.source.loader
        let read = loader.state(Calls.auditSample, params)
        let state: AuditState? =
            if case .loaded(let answer) = read {
                auditState(
                    answer, skipped: skipped, labelled: labelled, store: context.source.store,
                    now: context.now(), zone: context.zone)
            } else {
                nil
            }
        PlacePage(
            LookingBackWords.wasItRight,
            back: {
                BackLink(SetDeveloperWords.title) {
                    context.navigation.openTop(.settings(.developer))
                }
            },
            lead: { Phrase(state?.lead ?? LookingBackWords.auditLead, .lead) }
        ) {
            switch read {
            case .notAsked, .loading:
                EmptyView()
            case .failed:
                CouldNotReadHere {
                    Task { await loader.tryAgain(Calls.auditSample, params) }
                }
            case .loaded:
                if let state {
                    AuditShownView(shown: state.shown, context: context) { run in
                        skipped.insert(run)
                    } labelled: { run in
                        labelled.insert(run)
                        Task { await loader.tryAgain(Calls.auditSample, params) }
                    } seeSkipped: {
                        skipped = []
                    }
                    if !state.rates.isEmpty {
                        AuditRates(rows: state.rates)
                    }
                }
            }
        }
        .holdingRead(Calls.auditSample, params, in: loader)
    }
}

/// The run to label, or why there is none.
private struct AuditShownView: View {
    let shown: AuditShown
    let context: ScreenContext
    let skip: @MainActor (RunId) -> Void
    let labelled: @MainActor (RunId) -> Void
    let seeSkipped: @MainActor () -> Void

    var body: some View {
        switch shown {
        case .run(let facts):
            // A new run gets a new control, so a label sent for one run never
            // shows under the next.
            AuditRunCard(facts: facts, context: context) {
                skip(facts.run)
            } labelled: {
                labelled(facts.run)
            }
            .id(facts.run)
        case .skippedLeft(let count):
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(LookingBackWords.skippedLeft(count), .note)
                TextLink(LookingBackWords.seeSkippedAgain, action: seeSkipped)
            }
        case .allLabelled:
            Phrase(LookingBackWords.allLabelled, .note)
        case .empty:
            Phrase(LookingBackWords.nothingToLabel, .note)
        }
    }
}

/// One sampled run in its card: what started it, the reply as it was
/// delivered, what it changed, why it passed, and the question.
private struct AuditRunCard: View {
    let facts: AuditRunFacts
    let context: ScreenContext
    let skip: @MainActor () -> Void
    let labelled: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.related) {
                HStack(spacing: 0) {
                    SubjectNameView(name: facts.title, role: .auditRunHead)
                    Phrase(", " + facts.when, .auditRunHead)
                }
                if let first = facts.firstMessage {
                    MarkedTextView(
                        first, role: .auditFirstMessage, outsideLabel: ShellWords.fromOutside)
                }
            }
            OutsideBox(from: LookingBackWords.replyAsDelivered) {
                MarkedTextView(
                    facts.reply, role: .auditReply, outsideLabel: ShellWords.fromOutside)
            }
            VStack(alignment: .leading, spacing: Space.related) {
                NameValue(LookingBackWords.itChanged, nameWidth: 120) {
                    Phrase(facts.changed, .pairValue)
                }
                NameValue(LookingBackWords.verdict, nameWidth: 120) {
                    JobsLineView(facts.verdict, role: .pairValue)
                }
                NameValue(LookingBackWords.evidence, nameWidth: 120) {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        if facts.evidence.isEmpty {
                            Phrase(LookingBackWords.nothing, .pairValue)
                        }
                        ForEach(facts.evidence.indices, id: \.self) { index in
                            MarkedTextView(
                                facts.evidence[index], role: .pairValue,
                                outsideLabel: ShellWords.fromOutside)
                        }
                    }
                }
            }
            if let acts = context.acts {
                AuditLabelActs(
                    run: facts.run, zone: context.zone, acts: acts, skip: skip, labelled: labelled)
            }
        }
        .padding(Space.cards)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.sheet))
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
        .dropShadow(.card)
    }
}

/// "Was this right?" with Right, Wrong and Skip, and under them what came of
/// the label when it did not simply work. While a label is on its way the
/// buttons wait.
private struct AuditLabelActs: View {
    let run: RunId
    let zone: DrawingZone
    let skip: @MainActor () -> Void
    /// The label was saved.
    let labelled: @MainActor () -> Void
    @State private var label: ActControl<AuditLabelParams, AuditLabelReturns>
    @State private var pressed: String?

    init(
        run: RunId, zone: DrawingZone, acts: ActRunner, skip: @escaping @MainActor () -> Void,
        labelled: @escaping @MainActor () -> Void
    ) {
        self.run = run
        self.zone = zone
        self.skip = skip
        self.labelled = labelled
        _label = State(initialValue: acts.control(for: Calls.auditLabel))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.blocks) {
                Phrase(LookingBackWords.wasThisRight, .auditQuestion)
                    .frame(maxWidth: .infinity, alignment: .leading)
                labelButton(LookingBackWords.right, "right")
                labelButton(LookingBackWords.wrong, "wrong")
                ActButton(LookingBackWords.skip, kind: .line, state: .ready) { skip() }
            }
            .disabled(!label.state.isAtAnEnd)
            if let pressed {
                ActLines(control: label, zone: zone) { press(pressed) }
            }
        }
        .onChange(of: label.state) { _, state in
            if state == .done { labelled() }
        }
        // Nothing is confirmed, or sent again, from a page the owner left.
        .onDisappear { label.leave() }
    }

    private func labelButton(_ words: AppWords, _ value: String) -> some View {
        ActButton(
            words, kind: .line,
            state: pressed == value && isOnItsWay ? .sending : .ready
        ) { press(value) }
    }

    /// Whether the label is still on its way. Once no answer came, the press
    /// shows no working dot: the lines under it say what happened and offer
    /// to try again.
    private var isOnItsWay: Bool {
        switch label.state {
        case .sending, .confirming, .proving, .held: true
        default: false
        }
    }

    private func press(_ value: String) {
        pressed = value
        Task { await label.press(AuditLabelParams(run: run, label: value)) }
    }
}

/// "So far": every pass labelled, then each check, with how many were wrong.
private struct AuditRates: View {
    let rows: [AuditRateRow]

    var body: some View {
        RowGroup(LookingBackWords.soFar) {
            ForEach(rows) { row in
                // The row that adds the checks up has no line under its
                // title, and the canvas centres such a row.
                if row.about == nil && row.range == nil {
                    ListRow {
                        SubjectNameView(name: row.name, role: .itemTitle)
                    } trailing: {
                        Phrase(row.count, .auditCount)
                    }
                } else {
                    ListRow {
                        SubjectNameView(name: row.name, role: .itemTitle)
                    } detail: {
                        VStack(alignment: .leading, spacing: Space.inControl) {
                            if let about = row.about { Phrase(about, .itemDetail) }
                            if let range = row.range { Phrase(range, .itemDetail) }
                        }
                    } trailing: {
                        Phrase(row.count, .auditCount)
                    }
                }
            }
        }
    }
}
