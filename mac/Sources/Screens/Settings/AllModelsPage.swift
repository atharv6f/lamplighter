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

/// The table. A model with no price says why across the price columns.
private struct AllModelsTable: View {
    let rows: [AllModelsRow]

    var body: some View {
        Grid(alignment: .leading, horizontalSpacing: Space.inCard, verticalSpacing: 0) {
            GridRow {
                Phrase(AllModelsWords.model, .itemDetail)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Phrase(AllModelsWords.window, .itemDetail)
                Phrase(AllModelsWords.input, .itemDetail)
                Phrase(AllModelsWords.cached, .itemDetail)
                Phrase(AllModelsWords.output, .itemDetail)
            }
            .padding(.vertical, Space.related)
            ForEach(rows.indices, id: \.self) { index in
                Rectangle().fill(Palette.line2).frame(height: 1)
                    .gridCellUnsizedAxes(.horizontal)
                row(rows[index])
            }
        }
    }

    private func row(_ model: AllModelsRow) -> some View {
        GridRow {
            HStack(spacing: Space.related) {
                RecordTextView(model.name, role: .pairValue)
                if let place = model.place { AccountTitleView(place, role: .pairName) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            // An empty cell keeps the columns after it in their places.
            Phrase(model.window ?? "", .pairValue)
            switch model.cost {
            case .prices(let input, let cached, let output):
                Phrase(input, .pairValue)
                Phrase(cached, .pairValue)
                Phrase(output, .pairValue)
            case .words(let words):
                Phrase(words, .pairValue).gridCellColumns(3)
            }
        }
        .padding(.vertical, Space.blocks)
    }
}
