// The page of versions: every stored set-up of Lamplighter, the one in use
// and since when, the one going back puts in use, the owner's draft and
// putting it in use, and what differs between any two. Going back and
// putting the draft in use change how every later run behaves, so both take
// the strong confirmation.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of versions.
struct ConfigsPage: View {
    let context: ScreenContext
    @State private var acts: ConfigsActs
    /// The two versions the owner picked, or nil for the first pair.
    @State private var from: String?
    @State private var to: String?

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .configs) { _, _, context in
        AnyView(ConfigsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _acts = State(initialValue: ConfigsActs(context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let picked: (from: String, to: String)? =
            if let from, let to { (from, to) } else { nil }
        let state = configsState(
            loader.state(Calls.configList, ConfigListParams()),
            improvement: loader.state(Calls.improvementGet, ImprovementGetParams()), pair: picked,
            diff: { loader.state(Calls.configDiff, ConfigDiffParams(from: $0, to: $1)) },
            zone: context.zone)
        let compared: ConfigDiffParams? =
            if case .shown(let page) = state.page, let compare = page.compare {
                ConfigDiffParams(from: compare.from, to: compare.to)
            } else {
                nil
            }
        PlacePage(
            SkillsWords.versions,
            back: {
                // Named for the page it came from: the developer settings, or
                // the page of improvement.
                SkillsBack(
                    words: context.navigation.settingsOpenedFrom?.entry.words
                        ?? SkillsWords.improvement,
                    route: .improvement, navigation: context.navigation)
            },
            lead: { Phrase(SkillsWords.versionsLead, .lead) }
        ) {
            SkillsShown(read: state.page, tryAgain: tryAgain) { page in
                ConfigsParts(page: page, acts: acts, context: context, retryDiff: retryDiff) {
                    from, to in
                    self.from = from
                    self.to = to
                }
            }
        }
        .pickLists()
        .holdingRead(Calls.configList, ConfigListParams(), in: loader)
        .holdingRead(Calls.improvementGet, ImprovementGetParams(), in: loader)
        .readingAgain(after: acts.states) { tryAgain() }
        .task(id: compared) {
            if let compared { await loader.holdUntilCancelled(Calls.configDiff, compared) }
        }
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear { acts.leave() }
    }

    /// Reads the two versions compared again, after their read failed.
    private func retryDiff(_ compare: ConfigsCompare) {
        let loader = context.source.loader
        let params = ConfigDiffParams(from: compare.from, to: compare.to)
        Task { await loader.tryAgain(Calls.configDiff, params) }
    }

    private func tryAgain() {
        let loader = context.source.loader
        Task {
            await loader.tryAgain(Calls.configList, ConfigListParams())
            await loader.tryAgain(Calls.improvementGet, ImprovementGetParams())
        }
    }
}

/// The page's acts. The reader has none.
@MainActor private final class ConfigsActs {
    let goBack: ActControl<ImprovementGoBackParams, ImprovementGoBackReturns>?
    let useDraft: ActControl<ConfigUseDraftParams, ConfigUseDraftReturns>?

    init(_ acts: ActRunner?) {
        goBack = acts?.control(for: Calls.improvementGoBack)
        useDraft = acts?.control(for: Calls.configUseDraft)
    }

    /// Where each act is, in a fixed order, for reading again.
    var states: [ActState?] { [goBack?.state, useDraft?.state] }

    func leave() {
        goBack?.leave()
        useDraft?.leave()
    }
}

/// The page's parts once its read is in.
private struct ConfigsParts: View {
    let page: ConfigsShown
    let acts: ConfigsActs
    let context: ScreenContext
    let retryDiff: (ConfigsCompare) -> Void
    let pick: (String, String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            RowList {
                ForEach(Array(page.rows.enumerated()), id: \.offset) { _, row in
                    ConfigsRowView(row: row, goBack: acts.goBack, context: context)
                }
            }
            if let goBack = acts.goBack,
                let to = page.rows.first(where: { $0.control == .goBack })?.id
            {
                PageActAfter(control: goBack, zone: context.zone) {
                    Task { await goBack.press(ImprovementGoBackParams(to: to)) }
                }
            }
        }
        if let draft = page.draft {
            ConfigsDraftGroup(draft: draft, useDraft: acts.useDraft, zone: context.zone)
        }
        if let compare = page.compare {
            ConfigsCompareView(compare: compare, tryAgain: { retryDiff(compare) }, pick: pick)
        }
    }
}

/// A version's row: its id, where it stands, and what stands at its right.
private struct ConfigsRowView: View {
    let row: ConfigsRow
    let goBack: ActControl<ImprovementGoBackParams, ImprovementGoBackReturns>?
    let context: ScreenContext

    var body: some View {
        ListRow(
            title: { RecordTextView(RecordText(row.shortId, look: .mono), role: .itemTitle) },
            detail: { Phrase(row.detail, .itemDetail) },
            trailing: { control })
    }

    @ViewBuilder private var control: some View {
        switch row.control {
        case .inUse: Phrase(SkillsWords.inUse, .said)
        case .look:
            if context.opens(.candidate(row.id)) {
                TextLink(SkillsWords.look) { context.navigation.open(.candidate(row.id)) }
            }
        case .goBack:
            // Drawn for the reader too, off, so the row keeps its shape.
            ActButton(
                SkillsWords.goBackWithTouchID, kind: .line, height: .small,
                state: skillsButtonState(goBack)
            ) {
                Task { await goBack?.press(ImprovementGoBackParams(to: row.id)) }
            }
            .off(goBack == nil ? ActWords.notRunning : nil)
        case .none: EmptyView()
        }
    }
}

/// The owner's draft: why it cannot be put in use, or the press that puts
/// it in use.
private struct ConfigsDraftGroup: View {
    let draft: ConfigsDraft
    let useDraft: ActControl<ConfigUseDraftParams, ConfigUseDraftReturns>?
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            SettingsGroup {
                SettingsRow(
                    title: { Phrase(SkillsWords.yourDraft, .settingName) },
                    detail: {
                        Phrase(SkillsWords.yourDraftRow, .note)
                        if let problem = draft.problem {
                            MarkedTextView(
                                problem, role: .note, outsideLabel: ShellWords.fromOutside)
                        }
                    },
                    control: {
                        if let hash = draft.hash, draft.problem == nil {
                            ActButton(
                                SkillsWords.putIntoUse, kind: .line, height: .small,
                                state: skillsButtonState(useDraft)
                            ) {
                                Task {
                                    await useDraft?.press(ConfigUseDraftParams(draftHash: hash))
                                }
                            }
                            .off(useDraft == nil ? ActWords.notRunning : nil)
                        }
                    })
            }
            if let useDraft, let hash = draft.hash {
                PageActAfter(control: useDraft, zone: zone) {
                    Task { await useDraft.press(ConfigUseDraftParams(draftHash: hash)) }
                }
            }
        }
    }
}

/// The two versions compared, each picked from a menu, and each part that
/// differs between them, line by line.
private struct ConfigsCompareView: View {
    let compare: ConfigsCompare
    let tryAgain: () -> Void
    let pick: (String, String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            // The words stand on a line of their own and each menu names its
            // version by the id's start: a whole id is 64 characters, and two
            // of them held at full width beside the words left the words no
            // room, so they drew one letter to a line, as a tall empty gap.
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(SkillsWords.whatDiffers, .label)
                HStack(spacing: Space.blocks) {
                    ConfigsChoice(
                        side: SkillsWords.firstVersion, picked: compare.from,
                        choices: compare.choices
                    ) {
                        pick($0, compare.to)
                    }
                    Phrase(SkillsWords.and, .label)
                    ConfigsChoice(
                        side: SkillsWords.secondVersion, picked: compare.to,
                        choices: compare.choices
                    ) {
                        pick(compare.from, $0)
                    }
                }
            }
            SkillsShown(read: compare.parts, tryAgain: tryAgain) { parts in
                if parts.isEmpty {
                    Phrase(SkillsWords.nothingDiffers, .note)
                } else {
                    ForEach(Array(parts.enumerated()), id: \.offset) { _, part in
                        VStack(alignment: .leading, spacing: Space.blocks) {
                            SkillsTargetTitle(kind: part.surface, target: part.target, role: .label)
                            CodeBox {
                                ForEach(Array(part.lines.enumerated()), id: \.offset) { _, line in
                                    SkillsChangeLine(line: line)
                                }
                            }
                            if part.loosens { Phrase(SkillsWords.loosens, .note) }
                        }
                    }
                }
            }
        }
    }
}

/// One side of the comparison, called `side`: a version's id, or the draft,
/// as a pick of every choice.
private struct ConfigsChoice: View {
    let side: AppWords
    let picked: String
    let choices: [String]
    let pick: (String) -> Void

    var body: some View {
        // The closed pick shows the id's first 12 characters, as a run's
        // version is shown, so two fit beside each other.
        PickButton(side, chosen: spoken(picked)) {
            name(picked, showing: String(picked.prefix(12)))
        } entries: { close in
            ForEach(choices, id: \.self) { choice in
                Button {
                    pick(choice)
                    close()
                } label: {
                    name(choice, showing: choice)
                }
                .buttonStyle(.plain)
            }
        }
    }

    /// What VoiceOver says is picked: the draft in words, or the id.
    private func spoken(_ choice: String) -> String {
        choice == configsDraftName ? SkillsWords.draft.text : choice
    }

    /// The choice's name: the draft in words, a version by `id`, its id or
    /// the id's start.
    @ViewBuilder private func name(_ choice: String, showing id: String) -> some View {
        if choice == configsDraftName {
            Phrase(SkillsWords.draft, .itemTitle)
        } else {
            RecordTextView(RecordText(id, look: .mono), role: .itemTitle)
        }
    }
}
