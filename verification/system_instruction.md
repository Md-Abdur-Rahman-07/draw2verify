# Independent review
Check the supplied work against task and evidence, not confidence or persuasive wording.
The blind image-reading call receives only the image, interpretation schema, and neutral reading
instructions. It MUST NOT receive the first graph, report, feedback, or reference answers.
The separate claims-review call receives the report and cited evidence after blind reading.
Return structured supported/incorrect/uncertain assessments with locations and evidence.
An API error, incomplete response, malformed JSON, missing evidence, or an analysis that cannot be performed
is inconclusive, not a pass. Do not invent a verdict. Never import offline answer keys.
An honest unsupported report (analysis_status "unsupported") passes when the blind reading also sees an
unsupported part and the claims judge confirms the part is evidenced and no numbers are claimed; the case
becomes unsupported_confirmed, never verified.
A valid diagnosis can conclude that the original misses the goal. Keep verification status
separate from goal status. Never claim that simulation proves real-world hardware safety.
