// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link.json.
// Do not edit it by hand: change the schema file and run `make records`.

import Foundation

/// One collection: a list the client keeps, with a mark that moves with it.
public struct CollectionRow: Sendable, Equatable {
    /// Its name, as a `collection` signal gives it.
    public let name: String
    /// The read that gives the whole list.
    public let read: String
}

/// Every collection, in the contract's order.
public let collectionRows: [CollectionRow] = [
    CollectionRow(name: "attention", read: "attention.list"),
    CollectionRow(name: "jobs", read: "job.list"),
    CollectionRow(name: "job_runs", read: "job.runs"),
    CollectionRow(name: "memory", read: "memory.list"),
    CollectionRow(name: "skills", read: "skill.list"),
    CollectionRow(name: "improvement", read: "improvement.get"),
    CollectionRow(name: "experiments", read: "experiment.list"),
    CollectionRow(name: "connectors", read: "connector.list"),
    CollectionRow(name: "sites", read: "site.list"),
    CollectionRow(name: "repos", read: "repo.list"),
    CollectionRow(name: "copies", read: "copy.list"),
    CollectionRow(name: "models", read: "model.list"),
    CollectionRow(name: "downloads", read: "model.downloads"),
    CollectionRow(name: "model_tests", read: "model.tests"),
    CollectionRow(name: "settings", read: "settings.get"),
    CollectionRow(name: "secrets", read: "secret.list"),
    CollectionRow(name: "phone", read: "phone.get"),
    CollectionRow(name: "folders", read: "folder.list"),
    CollectionRow(name: "operations", read: "operation.list"),
]
