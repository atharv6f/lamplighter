// The step that looks for a model on this Mac. Three houses carry the names of
// the apps it looks in. It asks first, and looks only after "Check".

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The step.
struct CheckStep: View {
    let context: ScreenContext
    @State private var asked: Bool
    @State private var choice: FirstModelChoice

    init(context: ScreenContext) {
        self.context = context
        // A picture's fixture says whether "Check" was pressed.
        _asked = State(
            initialValue: context.setUp?.mayLookForModels
                ?? (context.local["setUp.asked"] == .bool(true)))
        let way = context.setUpWay
        // The model that was found is the one chosen, so the next step is done
        // too.
        _choice = State(
            initialValue: FirstModelChoice(context) { way.pass(.checkMac, .chooseModel) })
    }

    var body: some View {
        let loader = context.source.loader
        let state = macCheckState(
            asked: asked, state: context.state,
            apps: loader.state(Calls.modelOnApps, ModelOnAppsParams()),
            memory: loader.state(Calls.modelSuggest, ModelSuggestParams()),
            models: loader.state(Calls.modelList, ModelListParams()))
        let lit = state.houses.firstIndex(where: \.isLit)
        StreetStep(scene: .check(litHouse: lit, looked: state.houses.contains { $0.line != nil })) {
            ForEach(Array(state.houses.enumerated()), id: \.offset) { place, house in
                HouseSign(house: house, at: signPlace(place))
            }
            SpeechOnStreet(at: CGPoint(x: 70, y: 50), width: 560, tail: 34) {
                says(state.stage)
                ModelUseAfter(presses: choice.uses)
            } buttons: {
                HStack(spacing: StreetSpace.buttons) { buttons(state.stage) }
            }
            Phrase(state.foot, .onStreet)
                .onStreet(x: 330, y: StreetWindow.size.height - 41)
        }
        .background { if asked { reads } }
        .task(id: state.stage) { await follow(state.stage) }
        // A model given after a card asked: the press itself had ended.
        .onChange(of: choice.uses.isGiven) { _, given in if given { choice.given() } }
        .onDisappear { Task { await choice.leave() } }
    }

    /// The reads, held only once the owner said yes.
    private var reads: some View {
        let loader = context.source.loader
        return Color.clear
            .holdingRead(Calls.modelOnApps, ModelOnAppsParams(), in: loader)
            .holdingRead(Calls.modelSuggest, ModelSuggestParams(), in: loader)
            .holdingRead(Calls.modelList, ModelListParams(), in: loader)
    }

    @ViewBuilder private func says(_ stage: MacCheckStage) -> some View {
        switch stage {
        case .asking: Phrase(SetUpWords.mayICheck, .spoken)
        case .looking: Phrase(SetUpWords.looking, .spoken)
        case .couldNotRead: Phrase(SetUpWords.couldNotLook, .spoken)
        case .found(let model):
            MemoryLineText(SetUpWords.alreadyHave(model.short), role: .spoken)
        case .unseen(let app, let why): Phrase(SetUpWords.unseen(app.sign, why), .spoken)
        case .nothing: Phrase(SetUpWords.foundNone, .spoken)
        }
    }

    @ViewBuilder private func buttons(_ stage: MacCheckStage) -> some View {
        switch stage {
        case .asking: StreetPress(SetUpWords.check, .main) { look() }
        case .couldNotRead: StreetPress(SetUpWords.tryAgain, .main) { lookAgain() }
        case .unseen(_, let why) where why.mayPass:
            StreetPress(SetUpWords.check, .main) { lookAgain() }
        case .nothing, .unseen: StreetPress(SetUpWords.goOn, .main) { goOn() }
        case .found(let model):
            StreetPress(SetUpWords.goOn, .main) { Task { await choice.use(model.pick) } }
                .disabled(choice.isBusy)
        case .looking: EmptyView()
        }
        switch stage {
        case .found:
            StreetPress(SetUpWords.useAnother) { goOn() }.disabled(choice.isBusy)
        case .unseen(_, let why) where why.mayPass: skip
        case .asking, .looking, .couldNotRead: skip
        case .nothing, .unseen: EmptyView()
        }
    }

    private var skip: some View { StreetPress(SetUpWords.skip) { goOn() } }

    private func goOn() { context.setUpWay.pass(.checkMac) }

    private func look() {
        asked = true
        context.setUp?.mayLookForModels = true
    }

    private func lookAgain() {
        let loader = context.source.loader
        Task {
            await loader.tryAgain(Calls.modelOnApps, ModelOnAppsParams())
            await loader.tryAgain(Calls.modelSuggest, ModelSuggestParams())
            await loader.tryAgain(Calls.modelList, ModelListParams())
        }
    }

    /// Nothing tells of an app the owner opens, so one that is closed or still
    /// starts is looked at again every few seconds.
    private func follow(_ stage: MacCheckStage) async {
        guard case .unseen(_, let why) = stage, why.mayPass else { return }
        await context.source.loader.sendAgainUntilCancelled(
            Calls.modelOnApps, ModelOnAppsParams(), every: 5)
    }

    private func signPlace(_ house: Int) -> CGPoint {
        CGPoint(
            StreetScene.check(litHouse: nil, looked: false).place(StreetScene.houseSigns[house]))
    }
}

/// An app's sign on its house, with what was found there under it.
private struct HouseSign: View {
    let house: MacCheckHouse
    /// The middle of the sign's upper edge.
    let at: CGPoint

    /// Wider than any sign, so a long model's name stays near its house.
    private static let width: CGFloat = 180

    var body: some View {
        VStack(spacing: Space.inControl) {
            Phrase(house.app.sign, .sign)
                .frame(minHeight: 38)
                .padding(.horizontal, Space.blocks)
                .background(
                    house.isLit ? StreetPalette.light : StreetPalette.sign,
                    in: RoundedRectangle(cornerRadius: StreetSpace.sign))
            switch house.line {
            case .words(let words)?: Phrase(words, .inHouse)
            case .model(let name)?:
                RecordTextView(name, role: house.isLit ? .inLitHouse : .inHouse)
            case nil: EmptyView()
            }
        }
        .frame(width: Self.width)
        .accessibilityElement(children: .combine)
        .onStreet(x: at.x - Self.width / 2, y: at.y)
    }
}

extension TextRole {
    /// The name on a sign.
    fileprivate static let sign = TextRole(.streetButton, StreetPalette.ink, oneLine: true)
    /// What was found in a house.
    fileprivate static let inHouse = TextRole(.streetSmall, StreetPalette.onHouse, oneLine: true)
    /// The model that will be used.
    fileprivate static let inLitHouse = TextRole(
        .streetSmall.semibold, StreetPalette.light, oneLine: true)
}
