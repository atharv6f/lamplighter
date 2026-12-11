// The table of screens written from the locked contract: every screen once,
// and every call and step it names known to this app.

import Core
import LinkRecords
import Testing

@Test func theTableHoldsEachOfTheScreensOnce() {
    #expect(screenRows.count == 132)
    #expect(Set(screenRows.map(\.name)).count == screenRows.count)
}

@Test func everyCallAScreenNamesIsInTheSchema() {
    let known = Set(Calls.all.map(\.name))
    for row in screenRows {
        #expect(Set(row.calls).subtracting(known).isEmpty, "\(row.name)")
    }
}

/// The steps the contract names that are not commands the app runs: the key
/// is made through the key signer's port, the key's anchor is not run by the
/// app yet, and the owner's build has no updater.
private let stepsThatRunNoCommand: Set<String> = ["key_make", "key_anchor", "app_update"]

@Test func everyStepAScreenNamesIsInTheStepTable() {
    let known = Set(Step.allCases.map(\.rawValue)).union(stepsThatRunNoCommand)
    for row in screenRows {
        #expect(Set(row.steps).subtracting(known).isEmpty, "\(row.name)")
    }
}
