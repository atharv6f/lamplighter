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
    /// The texts whole, once read, where the answer held only their start.
    @State private var whole = CandidateWhole()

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
        let cutAfter: MarkedText? =
            if case .loaded(let answer) = read, answer.after.cut { answer.after } else { nil }
        let cutBefore: MarkedText? =
            if case .loaded(let answer) = read, let before = answer.before, before.cut {
                before
            } else {
                nil
            }
        PlacePage(
            title: {
                if case .shown(let page) = state.candidate {
                    HStack(spacing: 0) {
                        PageTitle(page.title + ": ")
                        PlainNameView(page.target, role: .pageTitle)
                    }
                }
            },
            back: {
                SkillsBack(
                    words: SkillsWords.skills, route: .skills, navigation: context.navigation)
            },
            lead: {
                if case .shown(let page) = state.candidate {
                    VStack(alignment: .leading, spacing: Space.related) {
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
                    CandidateWaitBand(
                        wait: wait, withdraw: acts.withdraw, press: { acts.pressWithdraw(page) })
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
                CandidatePressRow(page: page, acts: acts, zone: context.zone)
            }
        }
        .holdingRead(Calls.candidateGet, params, in: source.loader)
        .readingAgain(after: acts.states) { tryAgain() }
        .task(id: cutAfter?.whole) {
            guard let cutAfter else { return }
            whole.after = await candidateWholeChange(cutAfter, from: source)
        }
        .task(id: cutBefore?.whole) {
            guard let cutBefore else { return }
            whole.before = await candidateWholeChange(cutBefore, from: source)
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

    /// Where each act is, in a fixed order, for reading again.
    var states: [ActState?] { [tryIt?.state, promote?.state, withdraw?.state] }

    /// Starts the trial of the suggestion as the page shows it.
    func pressTry(_ page: CandidateShown) {
        guard let tryIt else { return }
        Task {
            await tryIt.press(
                CandidateTryParams(candidate: page.id, candidateRev: page.candidateRev))
        }
    }

    /// Puts the suggestion in use as the page shows it: after its trial, or
    /// without one where there is none to go through.
    func pressPromote(_ page: CandidateShown) {
        guard let promote else { return }
        Task {
            await promote.press(
                CandidatePromoteParams(
                    candidate: page.id, candidateRev: page.candidateRev,
                    notMeasured: page.presses == .putInUseOrWithdraw))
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
    let withdraw: ActControl<CandidateWithdrawParams, CandidateWithdrawReturns>?
    let press: () -> Void

    var body: some View {
        HStack(alignment: .center, spacing: Space.inCard) {
            Dot(.needs, size: .size9)
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(wait.when, .itemTitle)
                Phrase(wait.why, .itemDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            ActButton(SkillsWords.withdraw, kind: .line, state: skillsButtonState(withdraw)) {
                press()
            }
            .off(withdraw == nil ? ActWords.notRunning : nil)
        }
        .padding(.vertical, Space.inCard)
        .padding(.horizontal, Space.cards)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.amberBg))
    }
}

/// The exact change: what it is to, the change line by line, and the note
/// under it.
private struct CandidateChange: View {
    let page: CandidateShown

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: 0) {
                Phrase(page.changeLabel + ", ", .label)
                PlainNameView(page.target, role: .label)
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
private struct CandidatePressRow: View {
    let page: CandidateShown
    let acts: CandidateActs
    let zone: DrawingZone

    var body: some View {
        if page.presses != .none {
            VStack(alignment: .leading, spacing: Space.inCard) {
                HStack(spacing: Space.blocks) {
                    first
                    ActButton(
                        SkillsWords.withdraw, kind: .line, state: skillsButtonState(acts.withdraw)
                    ) { acts.pressWithdraw(page) }
                    .off(acts.withdraw == nil ? ActWords.notRunning : nil)
                }
                if let foot = page.foot { Phrase(foot, .note) }
                if let tryIt = acts.tryIt {
                    PageActAfter(control: tryIt, zone: zone) { acts.pressTry(page) }
                }
                if let promote = acts.promote {
                    PageActAfter(control: promote, zone: zone) { acts.pressPromote(page) }
                }
                if let withdraw = acts.withdraw {
                    PageActAfter(control: withdraw, zone: zone) { acts.pressWithdraw(page) }
                }
            }
        }
    }

    // The reader's page draws its presses too, turned off.
    @ViewBuilder private var first: some View {
        switch page.presses {
        case .tryOrWithdraw:
            ActButton(SkillsWords.tryIt, kind: .ink, state: skillsButtonState(acts.tryIt)) {
                acts.pressTry(page)
            }
            .off(acts.tryIt == nil ? ActWords.notRunning : nil)
        case .putInUseOrWithdraw: promoting(SkillsWords.putInUse)
        case .promoteOrWithdraw: promoting(SkillsWords.promote)
        case .promoteNowOrWithdraw: promoting(SkillsWords.promoteNow)
        case .none: EmptyView()
        }
    }

    private func promoting(_ label: AppWords) -> some View {
        ActButton(label, kind: .ink, state: skillsButtonState(acts.promote)) {
            acts.pressPromote(page)
        }
        .off(acts.promote == nil ? ActWords.notRunning : nil)
    }
}
