# NEXT 10.0 owner review

This draft delivers reviewed permanent deletion of eligible academic records, a broader converter with asynchronous multi-document inputs and review, and a passage-specific CBT highlight fix. It is **partial against the NEXT 10.0 master brief**. [Draft PR #158](https://github.com/bestwayec/lms/pull/158)

Eligible attempt removal deletes its retained grade and answers as reviewed. Result-only removal retains and voids the source attempt and preserves its answer records. Both modes review known homework and reward effects, keep unrelated records, and write an audit event. Existing assignment, financial, audit and live-attempt rules still apply. The [administrator matrix](NEXT_10_0_SUPERADMIN_MATRIX.md) records uncovered resources.

The converter adds deterministic file formats and can reconcile a separate answer key before Smart Builder handoff. Results from the shared, local benchmark quantify supported inputs and preserve uncertainty for missing answers. [Converter benchmark](NEXT_10_0_CONVERTER_BENCHMARK.md)

Owner acceptance still needs complete business-resource management, scoped service-account replacement, historical report snapshot regeneration, larger document and page-level processing, the remaining authoring review actions, and real-device and native Telegram verification. [Feature matrix](NEXT_10_0_FEATURE_MATRIX.md) · [Device matrix](NEXT_10_0_DEVICE_MATRIX.md) · [Test evidence](NEXT_10_0_TEST_RESULTS.md)

The branch was tested with local synthetic records. PR review, merge and deployment remain with the owner.
