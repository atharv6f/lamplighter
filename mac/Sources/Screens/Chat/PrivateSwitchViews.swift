// The Private switch: in a chat's message box with the model it uses under
// the box, on the home page, and in the forms that start a chat of another
// kind. In a chat a card asks before it is turned off.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension ChatViews {
    /// The Private switch in a chat.
    @MainActor static let privateSwitch = PartViewLine(line: ChatRoutes.privateSwitch) { context in
        AnyView(ChatPrivateSwitchPart(context: context))
    }
    /// The model that answers a private chat.
    @MainActor static let privateModel = PartViewLine(line: ChatRoutes.privateModel) { context in
        AnyView(PrivateModelPart(context: context))
    }
    /// The card before Private is turned off, and the answers of its acts.
    @MainActor static let privateCard = PartViewLine(line: ChatRoutes.privateCard) { context in
        AnyView(PrivateCardPart(context: context))
    }
    /// The Private switch of a chat not yet started.
    @MainActor static let homePrivate = PartViewLine(line: ChatRoutes.homePrivate) { context in
        AnyView(HomePrivatePart(context: context))
    }
}

extension View {
    /// Holds what the Private switch is worked out from, while a page that
    /// draws one is on screen.
    func holdingModels(in loader: ReadLoader) -> some View {
        holdingRead(Calls.modelList, ModelListParams(), in: loader)
            .holdingRead(Calls.modelProviders, ModelProvidersParams(), in: loader)
            .holdingRead(Calls.modelOnApps, ModelOnAppsParams(), in: loader)
            .holdingRead(Calls.modelDownloads, ModelDownloadsParams(), in: loader)
    }
}

/// The switch in a chat's message box.
private struct ChatPrivateSwitchPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part, let shown = context.source.privateSwitch(of: part.session) {
            let privacy = part.chat.privacy
            LabelledPrivateSwitch(
                isOn: Binding {
                    shown.isOn
                } set: { isOn in
                    Task { if isOn { await privacy.turnOn() } else { await privacy.pressOff() } }
                }
            )
            .disabled(!shown.canTurn || privacy.set?.state == .sending)
            .onChange(of: privacy.ready.uses.isGiven) { Task { await privacy.modelGiven() } }
        }
    }
}

/// The switch and the word beside it.
private struct LabelledPrivateSwitch: View {
    @Binding var isOn: Bool
    @Environment(\.ground) private var ground

    var body: some View {
        HStack(spacing: Space.related) {
            Toggle(isOn: $isOn) { Text(verbatim: PrivateWords.title.text) }
                .toggleStyle(
                    ground == .night
                        ? CanvasSwitchStyle.canvasSwitchOnNight : CanvasSwitchStyle.canvasSwitch)
            Phrase(PrivateWords.title, TextRole.switchLabel.on(ground))
                .accessibilityHidden(true)
        }
    }
}

/// Under the message box of a private chat: the model that answers it, a
/// button that opens the list to pick another.
private struct PrivateModelPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part
    @Environment(\.ground) private var ground

    var body: some View {
        if let part, let shown = context.source.privateSwitch(of: part.session),
            let name = shown.using
        {
            let ready = part.chat.privacy.ready
            let role = TextRole.note.on(ground)
            Button {
                ready.uses.flipList(of: .private)
            } label: {
                HStack(spacing: Space.inControl) {
                    IconView(.thisMac, size: .size14)
                        .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
                    HStack(spacing: 0) {
                        Phrase(PrivateWords.using, role)
                        RecordTextView(name, role: role)
                        Phrase(PrivateWords.onThisMac, role)
                    }
                }
                .lineLimit(1)
            }
            .buttonStyle(.press(.link))
            .disabled(ready.uses.assign == nil)
            .overlay(alignment: .bottom) {
                if ready.uses.picking == .private,
                    let list = context.source.chatModels(
                        of: part.session, typed: ready.uses.typed)
                {
                    ModelPickMenu(list: list, presses: ready.uses) { pick in
                        Task {
                            // A chat with a model of its own is given another
                            // of its own. Otherwise every private chat is.
                            if shown.isOwn {
                                ready.uses.closeList()
                                let menu = context.source.chatModelMenu(of: part.session)
                                await part.chat.model.pick(pick, standard: menu?.standardName)
                            } else {
                                await ready.pick(pick)
                            }
                        }
                    }
                    .offset(y: -Space.parts)
                }
            }
            .frame(maxWidth: .infinity)
        }
    }
}

/// Above the message box: the card that asks before Private is turned off,
/// and what came of the acts that turn it, give it a model and ask again.
private struct PrivateCardPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part {
            let privacy = part.chat.privacy
            if privacy.isAsking, let off = context.source.privateOffer(of: part.session)?.whenOff {
                ComposerNote {
                    Phrase(PrivateWords.turnOffTitle, .itemTitle)
                    AccountLineView(PrivateWords.sent(off), role: .note)
                } actions: {
                    Button(PrivateWords.cancel.text) { privacy.keep() }
                        .buttonStyle(.canvas(.line, height: .small))
                    Button(PrivateWords.turnOff.text) { Task { await privacy.turnOff() } }
                        .buttonStyle(.canvas(.ink, height: .small))
                }
            }
            ModelUseAfter(presses: privacy.ready.uses, zone: context.zone)
            if let set = privacy.set {
                SettingsActAfter(
                    control: set, zone: context.zone, confirm: { await set.pressConfirming() })
            }
            if let again = privacy.again {
                SettingsActAfter(
                    control: again, zone: context.zone, confirm: { await again.pressConfirming() })
            }
        }
    }
}

/// A note over the message box: what it says, and at its right what the
/// owner can press.
struct ComposerNote<Words: View, Actions: View>: View {
    @ViewBuilder let words: Words
    @ViewBuilder let actions: Actions

    var body: some View {
        HStack(spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) { words }
                .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: Space.related) { actions }
        }
        .padding(Space.inCard)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill))
    }
}

/// The switch on the home page.
private struct HomePrivatePart: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start

    var body: some View {
        if let start {
            StartPrivateSwitch(
                isOn: Binding {
                    start.isPrivate
                } set: {
                    start.isPrivate = $0
                }, context: context)
        }
    }
}

/// The switch of a chat not yet started, with its word. Nothing is drawn
/// where Private changes nothing.
struct StartPrivateSwitch: View {
    @Binding var isOn: Bool
    let context: ScreenContext

    var body: some View {
        if context.source.loader.drawsPrivate(isOn: isOn) {
            PrivateReadying(isOn: $isOn, context: context) { LabelledPrivateSwitch(isOn: $0) }
        }
    }
}

/// The switch alone, for a form's row that has its own words.
struct RowPrivateSwitch: View {
    let name: AppWords
    @Binding var isOn: Bool
    let context: ScreenContext

    var body: some View {
        PrivateReadying(isOn: $isOn, context: context) { isOn in
            Toggle(isOn: isOn) { Text(verbatim: name.text) }.toggleStyle(.canvasSwitch)
        }
    }
}

/// A switch that goes on once private chats have a model to use.
private struct PrivateReadying<Drawn: View>: View {
    @Binding var isOn: Bool
    let context: ScreenContext
    let draw: (Binding<Bool>) -> Drawn
    @State private var ready: PrivateReady

    init(
        isOn: Binding<Bool>, context: ScreenContext, draw: @escaping (Binding<Bool>) -> Drawn
    ) {
        _isOn = isOn
        self.context = context
        self.draw = draw
        let loader = context.source.loader
        _ready = State(
            initialValue: PrivateReady(acts: context.acts, loader: loader) { loader.privateOffer })
    }

    var body: some View {
        draw(
            Binding {
                isOn
            } set: { on in
                guard on else {
                    isOn = false
                    return
                }
                Task { if await ready.makeReady() { isOn = true } }
            }
        )
        .onChange(of: ready.uses.isGiven) { if ready.takeReady() { isOn = true } }
        .overlay(alignment: .bottomLeading) {
            // A refusal, or the card that asks about the model, drawn over
            // the box: the switch has no room of its own for either.
            VStack(alignment: .leading, spacing: Space.blocks) {
                ModelUseAfter(presses: ready.uses, zone: context.zone)
            }
            .frame(width: 520, alignment: .leading)
            .fixedSize(horizontal: false, vertical: true)
            .offset(y: -questionsModeListLift)
        }
        .onDisappear { ready.uses.leave() }
    }
}
