// The model a job runs on, as its form and its page show it: the main model or one of the
// settings by name. A job kept on this Mac goes on here while it names no
// model, whatever the main one is. So a paid main model is a choice of its own
// there, and the line under the choice says what picking it sends.

import LinkRecords

/// One model a job can be given.
public struct JobModelChoice: Sendable, Equatable {
    /// The model.
    public let model: RecordText
    /// What the form holds for it: its name in the settings, or none for the
    /// one a job with no model of its own runs on.
    public let own: String?
    /// Whether the job follows the main model with it.
    public let isMain: Bool
}

/// The models a job can be given, and the one its form holds.
public struct JobModels: Sendable, Equatable {
    /// The one its form holds.
    public let chosen: JobModelChoice
    /// Each one it can be given.
    public let choices: [JobModelChoice]
}

/// The models for this form. None where there is nothing to choose.
func jobModels(_ values: JobsFormValues, _ sources: ModelSources) -> JobModels? {
    jobModels(own: values.model, staysHereWithNone: values.goesOnHereWithNoModel, sources)
}

/// The models for a job that names `own`, or none. `staysHereWithNone` is whether
/// one that names none goes on here whatever the main model is.
private func jobModels(
    own: String?, staysHereWithNone: Bool, _ sources: ModelSources
) -> JobModels? {
    let models = sources.models
    let main = models.models.first { $0.name == models.main }
    let goesOnHere = staysHereWithNone && main?.onThisMac == false
    let usual = goesOnHere ? models.models.first { $0.name == models.private } : main
    guard let usual else { return nil }
    let first = JobModelChoice(model: modelShown(usual), own: nil, isMain: !goesOnHere)
    let others = models.models.filter { $0.canAnswer && $0.name != usual.name }.map {
        JobModelChoice(model: modelShown($0), own: $0.name, isMain: false)
    }
    let choices = [first] + others
    let chosen = own.map { own in
        // A job may name the model that is the usual one by now, or one that the
        // settings no longer have.
        own == usual.name
            ? first
            : choices.first { $0.own == own }
                ?? JobModelChoice(model: RecordText(own), own: own, isMain: false)
    }
    let shown = chosen ?? first
    guard choices.contains(where: { $0 != shown }) else { return nil }
    return JobModels(chosen: shown, choices: choices)
}

extension JobsFormValues {
    /// Whether the job stays on this Mac while its form names no model. One
    /// that is not set up yet starts on the main model like any other.
    var goesOnHereWithNoModel: Bool { isKept && job != nil }
}

extension ReadLoader {
    /// The models of the settings, once they are read, so that a job's card can say
    /// its model by the name they show.
    public var ownersModels: [Model] { modelSources?.models.models ?? [] }

    /// The models for a job's form. None until they are read, and where there
    /// is nothing to choose.
    public func jobModels(for values: JobsFormValues) -> JobModels? {
        modelSources.flatMap { Core.jobModels(values, $0) }
    }

    /// The models a job that is set up can be given.
    public func jobModels(of job: Job) -> JobModels? {
        modelSources.flatMap {
            Core.jobModels(own: job.model, staysHereWithNone: job.keptHere, $0)
        }
    }

    /// The paid model that reads what the job kept on this Mac, once it is given
    /// this one. The page says so first, and going on is the owner's yes.
    public func sentTo(_ job: Job, given choice: JobModelChoice) -> PaidModel? {
        // With none of its own a kept job goes on here.
        guard job.keptHere, let own = choice.own else { return nil }
        return paidModel(own: own)
    }

    /// The paid model that reads what was kept on this Mac, once the form is
    /// saved as it stands. The form says so, and sending it is the owner's yes.
    public func sentTo(_ values: JobsFormValues) -> PaidModel? {
        guard values.isKept, !(values.goesOnHereWithNoModel && values.model == nil) else {
            return nil
        }
        return paidModel(own: values.model)
    }

    /// Whom a drafted job sends what was kept on this Mac. None when it sends
    /// nothing. It is said also before the models are read, without a name.
    public func sentTo(_ draft: JobDraft) -> PaidModel? {
        guard draft.sendsOut == true else { return nil }
        return paidModel(own: draft.job.model)
            ?? PaidModel(model: RecordText(draft.job.model ?? ""), account: nil)
    }

    /// Whether a model on this Mac does the form's job, so that it may use an
    /// account that only such a model reads.
    public func staysHere(_ values: JobsFormValues) -> Bool {
        (values.goesOnHereWithNoModel && values.model == nil) || paidModel(own: values.model) == nil
    }
}
