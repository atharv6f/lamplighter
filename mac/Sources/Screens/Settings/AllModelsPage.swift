// The page of all models: a table of what each reads at once and what the
// company asks for it. Nothing here is pressed; the models page picks.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of all models.
struct AllModelsPage: View {
    let context: ScreenContext
    @State private var typed: String

    /// The route's view line.
    static let line = ViewLine(route: .settingsAllModels) { _, _, context in
        AnyView(AllModelsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    /// The page, with nothing typed, or in a picture what its fixture says.
    init(context: ScreenContext) {
        self.context = context
        if case .string(let typed) = context.local["settings.all_models_typed"] {
            _typed = State(initialValue: typed)
        } else {
            _typed = State(initialValue: "")
        }
    }

    var body: some View {
        let loader = context.source.loader
        PlacePage(
            AllModelsWords.title, width: .wide,
            back: { SettingsBack(page: .allModels, navigation: context.navigation) },
            action: { search }
        ) {
            switch allModelsState(loader: loader, typed: typed) {
            case .loading: EmptyView()
            case .couldNotRead: SettingsNotRead { readAgain() }
            case .listed(let rows):
                VStack(alignment: .leading, spacing: Space.blocks) {
                    if rows.isEmpty {
                        Phrase(ModelPickWords.nothingFound, .note)
                    } else {
                        AllModelsTable(rows: rows)
                    }
                    Phrase(AllModelsWords.note, .note)
                }
            }
        }
        .holdingRead(Calls.modelProviders, ModelProvidersParams(), in: loader)
        .holdingRead(Calls.modelOnApps, ModelOnAppsParams(), in: loader)
        .holdingRead(Calls.modelDownloads, ModelDownloadsParams(), in: loader)
    }

    private var search: some View {
        TextField(text: $typed, prompt: Text(verbatim: "")) {
            Text(verbatim: AllModelsWords.search.text)
        }
        .labelsHidden()
        .accessibilityLabel(Text(verbatim: AllModelsWords.search.text))
        .fieldLook()
        .emptyWords(AllModelsWords.search, isEmpty: typed.isEmpty)
        .frame(width: 220)
        .onExitCommand { typed = "" }
    }

    private func readAgain() {
        let loader = context.source.loader
        Task { await loader.tryAgain(Calls.modelList, ModelListParams()) }
        Task { await loader.tryAgain(Calls.modelProviders, ModelProvidersParams()) }
    }
}

/// The table. A model with no price says why across the price columns. An
/// account can offer hundreds, so only the rows in sight are drawn, and each
/// column has a width of its own to stay in line.
private struct AllModelsTable: View {
    let rows: [AllModelsRow]

    var body: some View {
        LazyVStack(alignment: .leading, spacing: 0) {
            line(vertical: Space.related) {
                Phrase(AllModelsWords.model, .note)
            } window: {
                Phrase(AllModelsWords.window, .note)
            } cost: {
                prices(
                    AllModelsWords.input, AllModelsWords.cached, AllModelsWords.output, .note)
            }
            ForEach(rows.indices, id: \.self) { index in
                Rectangle().fill(Palette.line2).frame(height: 1)
                row(rows[index])
            }
        }
    }

    private func row(_ model: AllModelsRow) -> some View {
        line(vertical: Space.blocks) {
            HStack(spacing: Space.related) {
                SettingsRecord(model.name, role: .pairValue)
                if let place = model.place { AccountTitleView(place, role: .pairName) }
            }
        } window: {
            if let window = model.window { Phrase(window, .pairValue) }
        } cost: {
            switch model.cost {
            case .prices(let input, let cached, let output):
                prices(input, cached, output, .pairValue)
            case .words(let words):
                Phrase(words, .pairValue)
            }
        }
    }

    private func line(
        vertical: CGFloat, @ViewBuilder name: () -> some View,
        @ViewBuilder window: () -> some View, @ViewBuilder cost: () -> some View
    ) -> some View {
        HStack(spacing: Space.inCard) {
            name().frame(maxWidth: .infinity, alignment: .leading)
            window().frame(width: Self.windowWidth, alignment: .leading)
            cost().frame(width: Self.costWidth, alignment: .leading)
        }
        .padding(.vertical, vertical)
    }

    private func prices(
        _ input: AppWords, _ cached: AppWords, _ output: AppWords, _ role: TextRole
    ) -> some View {
        HStack(spacing: 0) {
            Phrase(input, role).frame(width: Self.priceWidth, alignment: .leading)
            Phrase(cached, role).frame(width: Self.cachedWidth, alignment: .leading)
            Phrase(output, role).frame(width: Self.priceWidth, alignment: .leading)
        }
    }

    private static let windowWidth: CGFloat = 108
    private static let priceWidth: CGFloat = 92
    /// Its heading is the longest of the three.
    private static let cachedWidth: CGFloat = 104
    private static let costWidth = 2 * priceWidth + cachedWidth
}
