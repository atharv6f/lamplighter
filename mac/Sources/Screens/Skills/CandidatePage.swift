// The page of one suggested change, in full, before anything is done: who
// proposed it and why, where its trial stands with the warning for outside
// text, the band of the wait when it will put the change in use by itself,
// the exact change line by line, the evidence, and the presses its stage
// allows. Trying and promoting take the strong confirmation; withdrawing
// takes power away, so it is a press.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of one suggested change.
struct CandidatePage: View {
    let id: ConfigId
    let context: ScreenContext
    @State private var acts: CandidateActs
    /// The change's whole text, once read, when the answer held only its
    /// start.
    @State private var whole: MarkedText?

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .candidate) { route, _, context in
        guard case .candidate(let id) = route else { return AnyView(EmptyView()) }
        return AnyView(
            CandidatePage(id: id, context: context)
                .id(CandidatePageId(id: id, source: ObjectIdentifier(context.source))))
    }

    init(id: ConfigId, context: ScreenContext) {
        self.id = id
        self.context = context
        _acts = State(initialValue: CandidateActs(context.acts))
    }

    var body: some View {
        let source = context.source
        let params = CandidateGetParams(candidate: id)
        let read = source.loader.state(Calls.candidateGet, params)
        let state = candidateState(
            read, whole: whole, attention: source.store.attention, now: context.now(),
            zone: context.zone)
        let cut: MarkedText? =
            if case .loaded(let answer) = read, answer.after.cut { answer.after } else { nil }
        PlacePage(
            title: {
                if case .shown(let page) = state.candidate {
                    HStack(spacing: 0) {
                        PageTitle(page.title + ": ")
                        RecordTextView(page.target, role: .pageTitle)
                    }
                }
            },
            back: {
                SkillsBack(
                    words: SkillsWords.skills, route: .skills, navigation: context.navigation)
            },
            lead: {
                if case .shown(let page) = state.candidate {
                    VStack(alignment: .leading, spacing: 6) {
                        Phrase(page.proposed, .lead)
                        MarkedTextView(
                            page.reason, role: .lead, outsideLabel: ShellWords.fromOutside)
                        Phrase(page.lead, .lead)
                    }
                }
            }
        ) {
            SkillsShown(read: state.candidate, tryAgain: tryAgain) { page in
                if let wait = page.wait {
                    CandidateWaitBand(wait: wait, withdraw: { acts.pressWithdraw(page) })
                }
                CandidateChange(page: page)
                if !page.evidence.isEmpty {
                    RowGroup(SkillsWords.theEvidence) {
                        ForEach(Array(page.evidence.enumerated()), id: \.offset) { _, row in
                            ListRow(
                                title: { Phrase(row.title, .itemTitle) },
                                detail: { Phrase(row.detail, .itemDetail) },
                                trailing: { SkillsOutcome(row.outcome, verdict: row.verdict) })
                        }
                    }
                }
                if let wanted = page.wanted { Phrase(wanted, .note) }
                CandidatePresses(page: page, acts: acts, zone: context.zone)
            }
        }
        .holdingRead(Calls.candidateGet, params, in: source.loader)
        .task(id: cut?.whole) {
            guard let cut else { return }
            whole = await candidateWholeChange(cut, from: source)
        }
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear { acts.leave() }
    }

    private func tryAgain() {
        let loader = context.source.loader
        let params = CandidateGetParams(candidate: id)
        Task { await loader.tryAgain(Calls.candidateGet, params) }
    }
}

/// What tells two suggestion pages apart: the suggestion, and the source.
private struct CandidatePageId: Hashable {
    let id: ConfigId
    let source: ObjectIdentifier
}

/// The page's acts. The reader has none.
@MainActor private final class CandidateActs {
    let tryIt: ActControl<CandidateTryParams, CandidateTryReturns>?
    let promote: ActControl<CandidatePromoteParams, CandidatePromoteReturns>?
    let withdraw: ActControl<CandidateWithdrawParams, CandidateWithdrawReturns>?

    init(_ acts: ActRunner?) {
        tryIt = acts?.control(for: Calls.candidateTry)
        promote = acts?.control(for: Calls.candidatePromote)
        withdraw = acts?.control(for: Calls.candidateWithdraw)
    }

    /// Starts the trial of the suggestion as the page shows it.
    func pressTry(_ page: CandidateShown) {
        guard let tryIt else { return }
        Task {
            await tryIt.press(
                CandidateTryParams(candidate: page.id, candidateRev: page.candidateRev))
        }
    }

    /// Puts the suggestion in use, with its trial, as the page shows it.
    func pressPromote(_ page: CandidateShown) {
        guard let promote else { return }
        Task {
            await promote.press(
                CandidatePromoteParams(
                    candidate: page.id, candidateRev: page.candidateRev, notMeasured: false))
        }
    }

    func pressWithdraw(_ page: CandidateShown) {
        guard let withdraw else { return }
        Task { await withdraw.press(CandidateWithdrawParams(candidate: page.id)) }
    }

    func leave() {
        tryIt?.leave()
        promote?.leave()
        withdraw?.leave()
    }
}

/// The band of a suggestion the wait will put in use by itself, with
/// "Withdraw" beside it.
private struct CandidateWaitBand: View {
    let wait: CandidateWait
    let withdraw: () -> Void

    var body: some View {
        HStack(alignment: .center, spacing: 16) {
            Dot(.needs, size: .size9)
            VStack(alignment: .leading, spacing: 4) {
                Phrase(wait.when, .itemTitle)
                Phrase(wait.why, .itemDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Button(action: withdraw) { Text(verbatim: SkillsWords.withdraw.text) }
                .buttonStyle(.canvas(.line))
        }
        .padding(.vertical, 18)
        .padding(.horizontal, 22)
        .background(RoundedRectangle(cornerRadius: Radius.r16).fill(Palette.amberBg))
    }
}

/// The exact change: what it is to, the change line by line, and the note
/// under it.
private struct CandidateChange: View {
    let page: CandidateShown

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 0) {
                Phrase(page.changeLabel + ", ", .label)
                RecordTextView(page.target, role: .label)
            }
            CodeBox {
                ForEach(Array(page.change.enumerated()), id: \.offset) { _, line in
                    SkillsChangeLine(line: line)
                }
            }
            Phrase(page.changeNote, .note)
        }
    }
}

/// The presses its stage allows, the note under them, and the lines after
/// each act.
private struct CandidatePresses: View {
    let page: CandidateShown
    let acts: CandidateActs
    let zone: DrawingZone

    var body: some View {
        if page.presses != .none {
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 10) {
                    first
                    if let withdraw = acts.withdraw {
                        ActButton(
                            SkillsWords.withdraw, kind: .line, state: skillsButtonState(withdraw)
                        ) { acts.pressWithdraw(page) }
                    }
                }
                if let foot = page.foot { Phrase(foot, .note) }
                if let tryIt = acts.tryIt {
                    SkillsActAfter(control: tryIt, zone: zone) { acts.pressTry(page) }
                }
                if let promote = acts.promote {
                    SkillsActAfter(control: promote, zone: zone) { acts.pressPromote(page) }
                }
                if let withdraw = acts.withdraw {
                    SkillsActAfter(control: withdraw, zone: zone) { acts.pressWithdraw(page) }
                }
            }
        }
    }

    @ViewBuilder private var first: some View {
        switch page.presses {
        case .tryOrWithdraw:
            if let tryIt = acts.tryIt {
                ActButton(SkillsWords.tryIt, kind: .ink, state: skillsButtonState(tryIt)) {
                    acts.pressTry(page)
                }
            }
        case .promoteOrWithdraw, .promoteNowOrWithdraw:
            if let promote = acts.promote {
                ActButton(
                    page.presses == .promoteNowOrWithdraw
                        ? SkillsWords.promoteNow : SkillsWords.promote,
                    kind: .ink, state: skillsButtonState(promote)
                ) { acts.pressPromote(page) }
            }
        case .none: EmptyView()
        }
    }
}
