// "Try a rule": the rule as the owner made it or the service offered it,
// what it would have done to the owner's past questions, and "Add this
// rule" with "Not now". A rule the service says can never be added shows
// the service's reason in place of "Add this rule". Once added, the page
// goes back to the permissions.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Try a rule".
struct RuleTryPage: View {
    let context: ScreenContext
    let tried: SettingsRuleTried?
    @State private var presses: RuleTryPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsRuleTry) { route, _, context in
        guard case .settings(.ruleTry(let tried)) = route else { return AnyView(NeedsNewerPage()) }
        return AnyView(
            RuleTryPage(context: context, tried: tried).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, tried: SettingsRuleTried?) {
        self.context = context
        self.tried = tried
        _presses = State(initialValue: RuleTryPresses(acts: context.acts))
    }

    var body: some View {
        PlacePage(
            RuleTryWords.title,
            back: { SettingsBack(page: .ruleTry(tried), navigation: context.navigation) }
        ) {
            if let tried {
                RuleTryContent(tried: tried, presses: presses, context: context)
            } else {
                Phrase(RuleTryWords.noRule, .note)
            }
        }
        .onDisappear { presses.add?.leave() }
    }
}

/// The page with its rule: the trial is read for as long as it is shown.
private struct RuleTryContent: View {
    let tried: SettingsRuleTried
    let presses: RuleTryPresses
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let rules = loader.state(Calls.ruleList, RuleListParams())
        let state = ruleTryState(
            RuleTryInputs(
                state: context.state, tried: tried,
                trial: loader.state(Calls.ruleTry, tried.trialParams), rules: rules,
                facts: context.source.store.facts),
            presses: presses)
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(RuleTryWords.theRule, .label)
            SettingsRuleLine(shown: state.shown, decision: state.decision)
                .padding(.vertical, Space.blocks)
                .padding(.horizontal, Space.inCard)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
        }
        switch state.trial {
        case .loading: EmptyView()
        case .couldNotRead:
            SettingsNotRead {
                Task { await loader.tryAgain(Calls.ruleTry, tried.trialParams) }
            }
        case .tried(let counts):
            RuleTryCountsView(counts: counts)
            RuleTryControls(
                state: state, refused: counts.refused, tried: tried, rules: rules,
                presses: presses, context: context)
        }
        Phrase(RuleTryWords.neverOffered, .note)
            .holdingRead(Calls.ruleTry, tried.trialParams, in: loader)
            .holdingRead(Calls.ruleList, RuleListParams(), in: loader)
    }
}

/// The three counts under "Tried against your last" questions.
private struct RuleTryCountsView: View {
    let counts: RuleTryCounts

    var body: some View {
        RowGroup(RuleTryWords.triedAgainst(counts.lookedAt)) {
            ListRow(
                title: { Phrase(RuleTryWords.wouldRemove, .itemTitle) },
                detail: {
                    if counts.wouldRemove > 0 {
                        Phrase(RuleTryWords.saidYes(counts.wouldRemove), .itemDetail)
                    }
                },
                trailing: { Phrase(countWords(counts.wouldRemove), .said) })
            ListRow(
                title: { Phrase(RuleTryWords.stillAsk, .itemTitle) },
                detail: {
                    if counts.stillAsk > 0 {
                        Phrase(RuleTryWords.stillAskDetail, .itemDetail)
                    }
                },
                trailing: { Phrase(countWords(counts.stillAsk), .said) })
            ListRow(
                title: { Phrase(RuleTryWords.againstANo, .itemTitle) },
                trailing: { Phrase(countWords(counts.againstANo), .said) })
        }
    }
}

/// "Add this rule" and "Not now", or why the rule can never be added; then
/// the card of an add the service asks to confirm.
private struct RuleTryControls: View {
    let state: RuleTryState
    let refused: MarkedText?
    let tried: SettingsRuleTried
    let rules: ReadState<RuleListReturns>
    let presses: RuleTryPresses
    let context: ScreenContext

    var body: some View {
        if let refused {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(RuleTryWords.cannotAdd, .itemTitle)
                MarkedTextView(refused, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
            }
        }
        HStack(spacing: Space.blocks) {
            if state.add.drawn {
                ActButton(RuleTryWords.add, kind: .ink, state: state.act.button) {
                    Task { await add() }
                }
                .disabled(!state.add.sends)
            }
            Button(RuleTryWords.notNow.text) { goBack() }
                .buttonStyle(.canvas(.line))
        }
        .onChange(of: state.act) {
            // Added: back to the permissions, where the rule now stands, and
            // the form it was typed in starts empty.
            if state.act == .done {
                SettingsWindow.of(context.navigation).ruleAdded()
                goBack()
            }
        }
        if case .disabled(let off) = state.add {
            Phrase(off.controlsOffWords, .note)
        }
        if let control = presses.add {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await presses.confirm() },
                pressAgain: { await add() })
        }
    }

    private func add() async {
        guard case .loaded(let answer) = rules else { return }
        await presses.addRule(tried, draftHash: answer.draftHash) {
            guard
                case .loaded(let now) = context.source.loader.state(
                    Calls.ruleList, RuleListParams())
            else { return false }
            return now.draftHash == answer.draftHash
        }
    }

    private func goBack() {
        if context.navigation.canGoBack {
            context.navigation.back()
        } else {
            context.navigation.openTop(.settings(.permissions))
        }
    }
}

/// A rule in one line: what it decides, then what it is for, with a
/// command's words drawn as code and a tool by its plain name.
struct SettingsRuleLine: View {
    let shown: SettingsRuleShown
    let decision: ShownValue

    var body: some View {
        FlowRow(spacing: Space.inControl) {
            // The colon sits against the decision, as in "Allow: ...".
            HStack(spacing: 0) {
                SettingsShown(decision, role: .pairValue)
                Phrase(":", .pairValue)
            }
            switch shown {
            case .command(let words):
                Phrase(SettingsRuleWords.runCommand, .pairValue)
                RecordTextView(words, role: .pairValue)
            case .tool(let name):
                Phrase(SettingsRuleWords.useTool, .pairValue)
                PlainNameView(name, role: .pairValue)
            case .kind(let kind):
                SettingsShown(kind, role: .pairValue)
            }
        }
    }
}
