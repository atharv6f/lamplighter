// The reads that say which models there are, for every page that says who
// answers, or whom words are sent to.

import Core
import LinkRecords
import SwiftUI

extension View {
    /// Holds what the models are worked out from, while a page that says
    /// something of them is on screen.
    func holdingModels(in loader: ReadLoader) -> some View {
        holdingRead(Calls.modelList, ModelListParams(), in: loader)
            .holdingRead(Calls.modelProviders, ModelProvidersParams(), in: loader)
            .holdingRead(Calls.modelOnApps, ModelOnAppsParams(), in: loader)
            .holdingRead(Calls.modelDownloads, ModelDownloadsParams(), in: loader)
            .holdingRead(Calls.modelTests, ModelTestsParams(), in: loader)
    }
}
