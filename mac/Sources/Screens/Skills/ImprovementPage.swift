// The page "Improvement": the changes being tried and those that ended, each
// opening its suggestion, going back from the version in use, the limits on
// trials this month, the wait that may put a change in use by itself, and
// the rows that open the versions and the experiments. With only the model
// on this Mac, its limits are time on this Mac and when trials run.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page "Improvement".
struct ImprovementPage: View {
    let context: ScreenContext
    @State private var acts: ImprovementActs

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .improvement) { _, _, context in
        AnyView(ImprovementPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _acts = State(initialValue: ImprovementActs(context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let state = improvementState(
            loader.state(Calls.improvementGet, ImprovementGetParams()),
            candidates: loader.state(Calls.candidateList, improvementCandidates),
            attention: context.source.store.attention,
            onlyThisMac: loader.onlyThisMac, zone: context.zone)
        PlacePage(
            SkillsWords.improvement,
            back: {
                SkillsBack(
                    words: DeveloperWords.title, route: .developer,
                    navigation: context.navigation)
            },
            lead: { Phrase(SkillsWords.improvementLead, .lead) }
        ) {
            SkillsShown(read: state.page, tryAgain: tryAgain) { page in
                ImprovementParts(page: page, acts: acts, context: context)
            }
        }
        .holdingRead(Calls.improvementGet, ImprovementGetParams(), in: loader)
        .holdingRead(Calls.candidateList, improvementCandidates, in: loader)
        .readingAgain(after: acts.states) { tryAgain() }
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear { acts.leave() }
    }

    private func tryAgain() {
        let loader = context.source.loader
        Task {
            await loader.tryAgain(Calls.improvementGet, ImprovementGetParams())
            await loader.tryAgain(Calls.candidateList, improvementCandidates)
        }
    }
}

/// The candidates "Improvement" lists: the ended ones too.
private let improvementCandidates = CandidateListParams(ended: true)

/// The page's acts. The reader has none.
@MainActor private final class ImprovementActs {
    let goBack: ActControl<ImprovementGoBackParams, ImprovementGoBackReturns>?
    /// The wait's switch, and the month's hours: each its own control, so
    /// each draws the lines after its own act.
    let setWait: ActControl<ImprovementSetParams, ImprovementSetReturns>?
    let setHours: ActControl<ImprovementSetParams, ImprovementSetReturns>?

    init(_ acts: ActRunner?) {
        goBack = acts?.control(for: Calls.improvementGoBack)
        setWait = acts?.control(for: Calls.improvementSet)
        setHours = acts?.control(for: Calls.improvementSet)
    }

    /// Where each act is, in a fixed order, for reading again.
    var states: [ActState?] { [goBack?.state, setWait?.state, setHours?.state] }

    func leave() {
        goBack?.leave()
        setWait?.leave()
        setHours?.leave()
    }
}

/// The page's groups once its reads are in.
private struct ImprovementParts: View {
    let page: ImprovementShown
    let acts: ImprovementActs
    let context: ScreenContext

    var body: some View {
        if !page.beingTried.isEmpty {
            RowGroup(SkillsWords.beingTried) {
                ForEach(Array(page.beingTried.enumerated()), id: \.offset) { _, row in
                    ImprovementRowView(row: row, acts: acts, context: context)
                }
            }
        }
        if !page.changes.isEmpty {
            VStack(alignment: .leading, spacing: Space.inCard) {
                RowGroup(SkillsWords.changesSoFar) {
                    ForEach(Array(page.changes.enumerated()), id: \.offset) { _, row in
                        ImprovementRowView(row: row, acts: acts, context: context)
                    }
                }
                if let goBack = acts.goBack {
                    SkillsActAfter(control: goBack, zone: context.zone) {
                        if let to = page.changes.compactMap(\.goBackTo).first {
                            Task { await goBack.press(ImprovementGoBackParams(to: to)) }
                        }
                    }
                }
            }
        }
        ImprovementLimits(page: page, set: acts.setHours, context: context)
        ImprovementWaitGroup(wait: page.wait, set: acts.setWait, zone: context.zone)
        if context.opens(.configs) || context.opens(.experiments) {
            SettingsGroup(SkillsWords.theEvidence) {
                if context.opens(.configs) {
                    SettingsLinkRow(
                        title: { Phrase(SkillsWords.versions, .itemTitle) },
                        detail: { Phrase(SkillsWords.versionsRow, .itemDetail) },
                        action: { context.navigation.open(.configs) })
                }
                if context.opens(.experiments) {
                    SettingsLinkRow(
                        title: { Phrase(SkillsWords.experiments, .itemTitle) },
                        detail: { Phrase(SkillsWords.experimentsRow, .itemDetail) },
                        action: { context.navigation.open(.experiments) })
                }
            }
        }
    }
}

/// One change: what it is, where it stands, its outcome, and "Look", or on
/// the version in use, "Go back".
private struct ImprovementRowView: View {
    let row: ImprovementRow
    let acts: ImprovementActs
    let context: ScreenContext

    var body: some View {
        ListRow(
            title: { SkillsTargetTitle(kind: row.title, target: row.target, role: .itemTitle) },
            detail: { Phrase(row.detail, .itemDetail) },
            trailing: {
                VStack(alignment: .trailing, spacing: Space.inControl) {
                    HStack(spacing: Space.inCard) {
                        SkillsOutcome(
                            row.outcome, verdict: row.verdict, waitsForYou: row.waitsForYou)
                        if context.opens(.candidate(row.id)) {
                            TextLink(SkillsWords.look) {
                                context.navigation.open(.candidate(row.id))
                            }
                        }
                    }
                    // Drawn for the reader too, off, so the page keeps its shape.
                    if let to = row.goBackTo {
                        ActButton(
                            SkillsWords.goBack, kind: .line, height: .small,
                            state: skillsButtonState(acts.goBack)
                        ) {
                            Task { await acts.goBack?.press(ImprovementGoBackParams(to: to)) }
                        }
                        .off(acts.goBack == nil ? ActWords.notRunning : nil)
                    }
                }
            })
    }
}

/// The limits on trials this month, with the note under them.
private struct ImprovementLimits: View {
    let page: ImprovementShown
    let set: ActControl<ImprovementSetParams, ImprovementSetReturns>?
    let context: ScreenContext
    @State private var hours = ""
    @State private var changingHours = false

    var body: some View {
        SettingsGroup(SkillsWords.limitsThisMonth, note: page.limitsNote) {
            ForEach(Array(page.limits.enumerated()), id: \.offset) { _, limit in
                SettingsRow(
                    title: { Phrase(limit.title, .itemTitle) },
                    detail: { Phrase(limit.detail, .itemDetail) },
                    control: { control(limit.control) })
                if limit.control == .changeHours, changingHours, let set {
                    ImprovementHoursForm(hours: $hours, set: set, zone: context.zone) {
                        changingHours = false
                    }
                }
            }
        }
    }

    @ViewBuilder private func control(_ control: ImprovementLimitControl) -> some View {
        switch control {
        case .said(let words): Phrase(words, .said)
        case .changeInSettings:
            if context.opens(.settings(.limits)) {
                TextLink(SkillsWords.change) { context.navigation.open(.settings(.limits)) }
            }
        case .changeHours:
            if !changingHours {
                TextLink(SkillsWords.change) { changingHours = true }
                    .off(set == nil ? ActWords.notRunning : nil)
            }
        }
    }
}

/// The field that sets the month's hours on this Mac, in place.
private struct ImprovementHoursForm: View {
    @Binding var hours: String
    let set: ActControl<ImprovementSetParams, ImprovementSetReturns>
    let zone: DrawingZone
    let done: () -> Void

    private var number: Int? {
        Int(hours.trimmingCharacters(in: .whitespaces)).flatMap { $0 >= 1 ? $0 : nil }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.blocks) {
                TextField(text: $hours) { Text(verbatim: SkillsWords.hoursAMonth.text) }
                    .fieldLook()
                    .frame(width: 140)
                ActButton(
                    SkillsWords.save, kind: .ink, height: .small, state: skillsButtonState(set)
                ) { save() }
                .disabled(number == nil)
                Button(action: done) { Text(verbatim: SkillsWords.cancel.text) }
                    .buttonStyle(.canvas(.line, height: .small))
            }
            Phrase(SkillsWords.hoursRule, .note)
            SkillsActAfter(control: set, zone: zone) { save() }
        }
        // Done however the act got there: at once, after its card, or by
        // "Try again".
        .onChange(of: set.state == .done) { _, isDone in
            if isDone { done() }
        }
    }

    private func save() {
        guard let number else { return }
        Task { await set.press(ImprovementSetParams(machineHours: number)) }
    }
}

/// The wait's switch, and what its state means under it.
private struct ImprovementWaitGroup: View {
    let wait: ImprovementWait
    let set: ActControl<ImprovementSetParams, ImprovementSetReturns>?
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            waitGroup
            if let set {
                SkillsActAfter(control: set, zone: zone) {
                    turn(!wait.isOn)
                }
            }
        }
    }

    private var waitGroup: some View {
        SettingsGroup(SkillsWords.puttingInUse, note: wait.note) {
            SettingsRow(
                title: { Phrase(SkillsWords.putInUseByTheWait, .itemTitle) },
                detail: { Phrase(wait.detail, .itemDetail) },
                control: {
                    // A closure, not the method itself: Swift 6.3.3 crashes
                    // making the thunk that passes `turn` as the setter.
                    Toggle(isOn: Binding(get: { wait.isOn }, set: { on in turn(on) })) {
                        Text(verbatim: SkillsWords.putInUseByTheWait.text)
                    }
                    .toggleStyle(.canvasSwitch)
                    .disabled(set == nil || skillsButtonState(set) == .sending)
                })
        }
    }

    private func turn(_ on: Bool) {
        guard let set else { return }
        Task { await set.press(ImprovementSetParams(waitOn: on)) }
    }
}
