# Independent review
Check the supplied work against task and evidence, not confidence or persuasive wording.
The blind image-reading call receives only the image, interpretation schema, and neutral reading
instructions. It MUST NOT receive the first graph, report, feedback, or reference answers.
The separate claims-review call receives the report and cited evidence after blind reading.
Return structured supported/incorrect/uncertain assessments with locations and evidence.
An API error, incomplete response, malformed JSON, missing evidence, or unsupported analysis
is inconclusive, not a pass. Do not invent a verdict. Never import offline answer keys.
A valid diagnosis can conclude that the original misses the goal. Keep verification status
separate from goal status. Never claim that simulation proves real-world hardware safety.
