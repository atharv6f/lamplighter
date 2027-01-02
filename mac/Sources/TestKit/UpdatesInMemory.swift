// New versions of the app, and the one kept to go back to, in memory.

import Ports

/// A fake `AppUpdater`. What its list holds is a test's to set, and putting a
/// version in place only counts it.
public actor VersionList: AppUpdater {
    private let finds: UpdateLook
    private let fetched: @Sendable () async -> Void
    /// How many times the list was read.
    public private(set) var looks = 0
    /// How many times a version was fetched.
    public private(set) var fetches = 0
    /// The versions put in place.
    public private(set) var installed: [AppVersion] = []

    /// A list in which a look finds this. `fetched` runs once a version is
    /// fetched, before the app is asked whether it may go on.
    public init(_ finds: UpdateLook, fetched: @escaping @Sendable () async -> Void = {}) {
        self.finds = finds
        self.fetched = fetched
    }

    /// Gives what the list holds.
    public func look() -> UpdateLook {
        looks += 1
        return finds
    }

    /// Puts the version in place when it may.
    public func install(_ version: AppVersion, mayGoOn: @escaping @Sendable () async -> Bool)
        async
    {
        fetches += 1
        await fetched()
        if await mayGoOn() { installed.append(version) }
    }
}

/// A fake `KeptVersion`, with a record a test writes as the service would.
public actor KeptInMemory: KeptVersion {
    private var now: VersionRecord
    /// How many times the app was asked to keep a copy of itself.
    public private(set) var timesKept = 0
    /// The versions gone back to.
    public private(set) var wentBackTo: [Int] = []

    /// A record that says this.
    public init(accepted: Int? = nil, failed: Int? = nil) {
        now = VersionRecord(accepted: accepted, failed: failed)
    }

    /// The record as it is.
    public func record() -> VersionRecord { now }
    /// Counts it.
    public func keepThisApp() { timesKept += 1 }
    /// Notes the version.
    public func goBack(to number: Int) { wentBackTo.append(number) }

    /// The service or its starting program writes the record.
    public func write(accepted: Int?, failed: Int?) {
        now = VersionRecord(accepted: accepted, failed: failed)
    }
}
