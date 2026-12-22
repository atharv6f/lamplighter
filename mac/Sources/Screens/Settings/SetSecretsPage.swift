// The secrets page and the page that adds a secret. A secret's value never
// reaches a screen's state: the page that adds one holds what is typed in
// the field's own box, which gives it to the step at the press. Each row
// checks, replaces or removes its secret; a removal runs only from its
// card's second press. The scan of saved data is work the page follows.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The secrets page.
struct SetSecretsPage: View {
    let context: ScreenContext
    @State private var presses: SetSecretsPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsSecrets) { _, _, context in
        AnyView(SetSecretsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(
            initialValue: SetSecretsPresses(
                acts: context.acts, steps: context.steps, source: context.stepSource))
    }

    var body: some View {
        let loader = context.source.loader
        let state = setSecretsState(
            SetSecretsInputs(
                state: context.state, secrets: loader.state(Calls.secretList, SecretListParams()),
                facts: context.source.store.facts, operations: context.source.store.operations,
                zone: context.zone, connectionsOpen: context.opens(.connections)),
            presses: presses)
        PlacePage(
            SetSecretsWords.title,
            back: { SettingsBack(page: .secrets, navigation: context.navigation) },
            lead: { Phrase(SetSecretsWords.lead, .lead) }
        ) {
            switch state.rows {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.secretList, SecretListParams()) }
                }
            case .listed(let rows):
                SettingsGroup {
                    ForEach(rows.indices, id: \.self) { index in
                        SetSecretsRowView(row: rows[index], presses: presses, context: context)
                    }
                }
            }
            HStack(spacing: Space.blocks) {
                if state.add {
                    Button(SetSecretsWords.addSecret.text) {
                        context.navigation.open(.settings(.secretAdd(name: nil)))
                    }
                    .buttonStyle(.canvas(.line))
                }
                SettingsScanButton(
                    words: SetSecretsWords.scan, scan: state.scan,
                    start: { await presses.startScan() })
            }
            SettingsScanView(scan: state.scan)
            if let control = presses.scan {
                SettingsActAfter(
                    control: control, zone: context.zone,
                    confirm: { await control.pressConfirming() },
                    pressAgain: { await presses.startScan() })
            }
            if state.signIns {
                SettingsGroup {
                    SettingsLinkRow(
                        title: { Phrase(SetSecretsWords.signIns, .itemTitle) },
                        detail: { Phrase(SetSecretsWords.signInsDetail, .itemDetail) },
                        action: { context.navigation.openTop(.connections) })
                }
            }
        }
        .holdingRead(Calls.secretList, SecretListParams(), in: loader)
        .onDisappear { presses.scan?.leave() }
    }
}

/// One secret: its name and use, whether it works, and its controls, with
/// the card of its removal under it.
private struct SetSecretsRowView: View {
    let row: SetSecretsRow
    let presses: SetSecretsPresses
    let context: ScreenContext

    var body: some View {
        SettingsRow(
            title: { name },
            detail: { detail },
            control: { controls })
        if case .known(let secret) = row.secret {
            if case .drawn(let stage) = row.remove {
                SettingsStepAfter(
                    stage: stage,
                    words: SettingsStepWords(
                        card: SetSecretsWords.removeCard, confirm: SetSecretsWords.remove,
                        running: SetSecretsWords.removing, done: SetSecretsWords.removed),
                    confirm: { await presses.remove(secret) },
                    cancel: { presses.cancelRemove(secret) })
            }
            if let notTold = row.notTold {
                HStack(spacing: Space.blocks) {
                    Phrase(SetSecretsWords.notTold, .note)
                    TextLink(SetSecretsWords.tellNow) { Task { await presses.tellNow(secret) } }
                        .disabled(!notTold.sends)
                }
            }
        }
    }

    @ViewBuilder private var name: some View {
        switch row.secret {
        case .known(let secret): Phrase(secret.words, .itemTitle)
        case .notKnown(let name): RecordTextView(name, role: .itemTitle)
        }
    }

    @ViewBuilder private var detail: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            if case .known(let secret) = row.secret {
                if let use = secret.use { Phrase(use, .itemDetail) }
            }
            if !row.isSet {
                Phrase(SetSecretsWords.notSet, .note)
            } else if let checked = row.checked {
                switch checked.found {
                case .works:
                    Outcome(.pass, checkedWords(SetSecretsWords.works, checked.when))
                case .inKeychain:
                    Outcome(.pass, checkedWords(SetSecretsWords.inKeychain, checked.when))
                case .doesNotWork:
                    Outcome(.fail, SetSecretsWords.doesNotWork)
                }
            }
        }
    }

    /// The words of a check that found the secret, with when.
    private func checkedWords(_ words: AppWords, _ when: AppWords?) -> AppWords {
        when.map { words + " " + $0 } ?? words
    }

    @ViewBuilder private var controls: some View {
        if case .known(let secret) = row.secret {
            HStack(spacing: Space.related) {
                if row.check.drawn {
                    ActButton(
                        SetSecretsWords.check, kind: .line, height: .small,
                        state: row.checkAct.button
                    ) { Task { await presses.check(secret) } }
                    .disabled(!row.check.sends)
                }
                if row.put {
                    Button((row.isSet ? SetSecretsWords.replace : SetSecretsWords.add).text) {
                        context.navigation.open(.settings(.secretAdd(name: secret.rawValue)))
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                }
                if case .drawn(let stage) = row.remove {
                    SettingsStepButton(
                        words: SetSecretsWords.remove, kind: .remove, stage: stage,
                        ask: { presses.askRemove(secret) })
                }
            }
        }
    }
}

/// The control that starts the scan of saved data.
struct SettingsScanButton: View {
    let words: AppWords
    let scan: SetSecretsScan
    let start: @MainActor () async -> Void

    var body: some View {
        if scan.may.drawn {
            ActButton(words, kind: .line, state: scan.act.button) { Task { await start() } }
                .disabled(!scan.may.sends || scan.running)
        }
    }
}

/// The scan of saved data while it runs, then what it found.
struct SettingsScanView: View {
    let scan: SetSecretsScan

    var body: some View {
        switch scan.progress {
        case nil: EmptyView()
        case .running(let part, _)?:
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(SetSecretsWords.scanning, .note)
                ProgressBar(part ?? 0)
            }
        case .done(let result)?:
            VStack(alignment: .leading, spacing: Space.inControl) {
                if result.hits == 0 {
                    Outcome(.pass, SetSecretsWords.noTrace)
                } else {
                    Outcome(.fail, SetSecretsWords.found)
                    ForEach(result.lines.indices, id: \.self) { index in
                        MarkedTextView(
                            result.lines[index], role: .itemDetail,
                            outsideLabel: ShellWords.fromOutside)
                    }
                }
                FlowRow(spacing: Space.inControl) {
                    Phrase(SetSecretsWords.lookedIn, .note)
                    // A comma after each place but the last, kept on the
                    // place's line, so places of two words read apart.
                    ForEach(result.lookedIn.indices, id: \.self) { index in
                        HStack(spacing: 0) {
                            RecordTextView(RecordText(result.lookedIn[index]), role: .note)
                            if index < result.lookedIn.count - 1 {
                                Phrase(",", .note)
                            }
                        }
                    }
                }
            }
        case .stopped?: Phrase(SetSecretsWords.scanStopped, .note)
        case .failed?, .notReadable?: Phrase(ReadWords.couldNotRead, .note)
        }
    }
}

/// The page that adds a secret: which one, its value typed once into the
/// field's box, "Save to the Keychain", then what the service found and the
/// scan of saved data.
struct SecretAddPage: View {
    let context: ScreenContext
    @State private var presses: SecretAddPresses
    @State private var box = SecretBox()

    /// The route's view line.
    static let line = ViewLine(route: .settingsSecretAdd) { route, _, context in
        guard case .settings(.secretAdd(let name)) = route else {
            return AnyView(NeedsNewerPage())
        }
        let picked = name.flatMap(SettingsSecret.init(rawValue:)) ?? .anthropic
        return AnyView(
            SecretAddPage(context: context, picked: picked).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, picked: SettingsSecret) {
        self.context = context
        // Only the first run's "Add a key" goes back into the set-up; from
        // the secrets page, the page stays to show what was saved.
        let fromFirstRun = secretAddOpenedFromFirstRun(context.navigation.trail)
        _presses = State(
            initialValue: SecretAddPresses(
                acts: context.acts, steps: context.steps, source: context.stepSource,
                picked: picked,
                whenSaved: { if fromFirstRun { context.setUp?.savedAKey() } }))
    }

    var body: some View {
        let state = secretAddState(
            SecretAddInputs(
                state: context.state, facts: context.source.store.facts,
                operations: context.source.store.operations),
            presses: presses)
        PlacePage(
            SecretAddWords.title,
            back: {
                SettingsBack(
                    page: .secretAdd(name: state.picked.rawValue), navigation: context.navigation)
            },
            lead: { Phrase(SecretAddWords.lead, .lead) }
        ) {
            SettingsGroup {
                SettingsRow(
                    title: { Phrase(SecretAddWords.which, .itemTitle) },
                    control: {
                        SettingsPicker(
                            shown: .words(state.picked.words),
                            choices: SettingsSecret.allCases.map { (value: $0, words: $0.words) },
                            chosen: state.picked
                        ) { presses.picked = $0 }
                    })
                SettingsRow(
                    title: { Phrase(SecretAddWords.value, .itemTitle) },
                    detail: { Phrase(SecretAddWords.valueDetail, .itemDetail) },
                    control: { SecretField(SecretAddWords.field, box: box).frame(width: 240) })
            }
            .zIndex(1)
            if case .drawn(let stage) = state.save {
                ActButton(
                    SecretAddWords.save, kind: .ink,
                    state: stage == .running ? .sending : .ready
                ) { Task { await presses.save(box.take()) } }
                .disabled(box.isEmpty || stage == .running)
                SecretAddEnded(stage: stage)
            }
            if let notTold = state.notTold {
                HStack(spacing: Space.blocks) {
                    Phrase(SetSecretsWords.notTold, .note)
                    TextLink(SetSecretsWords.tellNow) { Task { await presses.tellNow() } }
                        .disabled(!notTold.sends)
                }
            }
            if let found = state.found {
                SecretAddFoundView(picked: state.picked, found: found)
            }
            SettingsGroup(SecretAddWords.checkGroup) {
                SettingsRow(
                    title: { Phrase(SecretAddWords.savedData, .itemTitle) },
                    detail: {
                        if let detail = state.scanDetail {
                            Phrase(detail, .itemDetail)
                        }
                        SettingsScanView(scan: state.scan)
                    },
                    control: {
                        SettingsScanButton(
                            words: state.scanControl, scan: state.scan,
                            start: { await presses.startScan() })
                    })
            }
            if let control = presses.scan {
                SettingsActAfter(
                    control: control, zone: context.zone,
                    confirm: { await control.pressConfirming() },
                    pressAgain: { await presses.startScan() })
            }
        }
        .onDisappear {
            box.clear()
            presses.scan?.leave()
        }
    }
}

/// How the save ended, when it did not do its work.
private struct SecretAddEnded: View {
    let stage: SettingsStepStage

    var body: some View {
        if case .ended(let outcome) = stage, let saying = outcome.saying {
            switch saying {
            case .words(let words): Outcome(.fail, words)
            case .message(let message):
                HStack(spacing: Space.related) {
                    Dot(.fail)
                    RecordTextView(message, role: .note)
                }
            }
        }
    }
}

/// What the service found when it read the secret again.
private struct SecretAddFoundView: View {
    let picked: SettingsSecret
    let found: SecretAddFound

    var body: some View {
        SettingsGroup(SecretAddWords.checkGroup) {
            SettingsRow(
                title: { Phrase(picked.words, .itemTitle) },
                detail: { Phrase(words, .itemDetail) },
                control: {
                    if found == .missing {
                        Outcome(.fail, SecretAddWords.missingMark)
                    } else {
                        Outcome(.pass, SecretAddWords.foundMark)
                    }
                })
        }
    }

    private var words: AppWords {
        switch found {
        case .works: SecretAddWords.foundWorks
        case .doesNotWork: SecretAddWords.foundDoesNotWork
        case .notChecked: SecretAddWords.foundNotChecked
        case .missing: SecretAddWords.missing
        }
    }
}
