// The way through the first-time set-up: which step comes next, what is kept
// so that a set-up left part way goes on where it was, and where it ends.

import LinkRecords
import Ports

extension SetUpPage {
    /// The switch that says this step is behind the owner. The welcome has
    /// none, since its press begins the set-up, and nor has the last page.
    var behind: AppSetting? {
        switch self {
        case .checkMac: .setUpPastCheck
        case .chooseModel: .setUpPastModel
        case .connectApps: .setUpPastApps
        case .welcome, .ready: nil
        }
    }
}

/// Moves the window through the set-up's steps. A step is skipped or done;
/// either way it is not asked again.
@MainActor public struct SetUpWay {
    private let navigation: Navigation
    private let switches: AppSwitches

    /// The way of one window, with the switches that remember it.
    public init(navigation: Navigation, switches: AppSwitches) {
        self.navigation = navigation
        self.switches = switches
    }

    /// Whether the set-up was begun and has not come to its end.
    public var isUnderWay: Bool { switches.value(of: .settingUp) }

    /// The welcome's press worked: the set-up begins, with every step ahead.
    public func begin() {
        for page in SetUpPage.allCases {
            if let behind = page.behind { switches.set(behind, to: false) }
        }
        switches.set(.settingUp, to: true)
        goOn()
    }

    /// Back to the welcome, whose press begins the set-up anew.
    public func startOver() {
        switches.set(.settingUp, to: false)
        navigation.openTop(.setUp(.welcome))
    }

    /// The owner is done with these steps, or skipped them. Outside the set-up,
    /// where the app asks only for a model, the look for one is followed by the
    /// choice, and then the owner goes home.
    public func pass(_ pages: SetUpPage...) {
        guard isUnderWay else {
            navigation.openTop(pages == [.checkMac] ? .setUp(.chooseModel) : .home)
            return
        }
        for page in pages {
            if let behind = page.behind { switches.set(behind, to: true) }
        }
        goOn()
    }

    /// Back from the choice of a model to the look for one on this Mac, whose
    /// model the owner passed over.
    public func lookForModelAgain() {
        switches.set(.setUpPastCheck, to: false)
        navigation.openTop(.setUp(.checkMac))
    }

    /// The owner wants no model now. The app remembers it, and asks again by
    /// itself only once it had a model and lost it.
    public func skipModel() {
        switches.set(.skippedModel, to: true)
        pass(.chooseModel)
    }

    /// Opens the first step still ahead.
    public func goOn() {
        let ahead = SetUpPage.allCases.first { page in
            page.behind.map { !switches.value(of: $0) } ?? false
        }
        navigation.openTop(.setUp(ahead ?? .ready))
    }

    /// The last page's two presses: the tour, or a new chat.
    public func finish(showingAround: Bool) {
        switches.set(.settingUp, to: false)
        navigation.openTop(showingAround ? .tour(.first) : .home)
    }
}
