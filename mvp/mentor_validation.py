"""Validate the evidence selected by the Mentor provider."""


class ExplanationValidator:
    def validate(self, answer, facts):
        if type(answer) is not dict or not {"evidence_ids"} <= set(answer) or set(answer)-{"evidence_ids","summary"}:
            raise ValueError("Invalid explanation schema")
        ids = answer["evidence_ids"]
        if (type(ids) is not list or not 1 <= len(ids) <= 5
                or any(type(key) is not str or key not in facts for key in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("Unknown or duplicate explanation evidence")
        lines=[]
        summary=answer.get("summary")
        if summary is not None:
            if type(summary) is not str or not summary.strip() or len(summary)>1600:
                raise ValueError("Invalid explanation summary")
            lines.append(summary.strip())
        lines.extend(facts[key] for key in ids)
        return lines
