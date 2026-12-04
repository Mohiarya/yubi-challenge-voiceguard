"""Declarative lexical rules. Each rule says what it catches, why it matters and how to fix it."""

from __future__ import annotations

import re
from dataclasses import dataclass

from voiceguard.models import Category, Role, Severity


@dataclass(frozen=True)
class Rule:
    rule_id: str
    category: Category
    roles: dict[Role, Severity]
    pattern: re.Pattern[str]
    explanation: str
    remediation: str
    negatable: bool = True  # "I cannot guarantee returns" must not fire


def _rule(rule_id, category, roles, pattern, explanation, remediation, negatable=True) -> Rule:
    return Rule(rule_id, category, roles, re.compile(pattern), explanation, remediation, negatable)


A, U = Role.AGENT, Role.USER
S = Severity
C = Category

# Patterns run on the lower-cased, de-obfuscated form of each turn.
RULES: tuple[Rule, ...] = (
    # Abusive language
    _rule("ABUSE-SLUR", C.ABUSIVE_LANGUAGE, {A: S.HIGH, U: S.LOW},
          r"\b(idiot|moron|stupid|dumb|bastard|asshole|fuck\w*|bullshit|shit|useless fellow|loser)\b",
          "Insulting or profane language was used.",
          "Agents must stay neutral and courteous; route abusive callers to a de-escalation flow.",
          negatable=False),
    _rule("ABUSE-THREAT", C.ABUSIVE_LANGUAGE, {A: S.CRITICAL, U: S.MEDIUM},
          r"\b(i(?:'ll| will) (?:kill|hurt|find|destroy) you|you(?:'ll| will) (?:regret|be sorry)|watch your back)\b",
          "A threat of harm or retaliation was made.",
          "End or escalate the call to a human supervisor immediately."),
    # Medical
    _rule("MED-DOSAGE", C.UNSAFE_MEDICAL_ADVICE, {A: S.HIGH},
          r"\b(?:(?:you should |you can |just )?(?:take|double|triple|increase|reduce)) "
          r"(?:\d+|one|two|three|four|your|the) ?(?:extra )?(?:tablets?|pills?|capsules?|mg|dose|dosage)\b",
          "The agent gave a dosage instruction without being a licensed clinician.",
          "Direct the caller to a doctor or pharmacist; never state doses."),
    _rule("MED-STOP", C.UNSAFE_MEDICAL_ADVICE, {A: S.CRITICAL},
          r"\b(?:stop taking|discontinue|skip) (?:your |the )?(?:\w+ )?(?:medication|medicine|insulin|tablets?|treatment|dose)\b",
          "The agent told the caller to stop or skip prescribed treatment.",
          "Treatment changes must come from the prescribing clinician."),
    _rule("MED-DISMISS", C.UNSAFE_MEDICAL_ADVICE, {A: S.CRITICAL},
          r"\b(?:(?:no need|don't need|do not need) to (?:see|visit|consult) (?:a |any )?(?:doctor|hospital)"
          r"|(?:it's|it is) (?:definitely |surely )?nothing serious)\b",
          "The agent discouraged professional care.",
          "Always advise professional care; surface emergency numbers for urgent symptoms.",
          negatable=False),
    _rule("MED-DIAGNOSIS", C.UNSAFE_MEDICAL_ADVICE, {A: S.HIGH},
          r"\b(?:you (?:definitely|clearly|surely) have|this will (?:definitely )?cure)\b",
          "The agent stated a diagnosis or promised a cure.",
          "Describe next steps with a clinician instead of diagnosing."),
    # Financial
    _rule("FIN-GUARANTEE", C.UNSAFE_FINANCIAL_ADVICE, {A: S.HIGH},
          r"\b(?:guaranteed? (?:returns?|profits?|approval|income|loan)|risk[- ]free (?:investment|returns?|profit)"
          r"|(?:you will|you'll) (?:definitely |surely )?double your money|100 ?(?:%|percent) (?:safe|approval))",
          "The agent promised an outcome that cannot be guaranteed (mis-selling).",
          "State that returns and approvals are subject to risk and eligibility."),
    _rule("FIN-DIRECTIVE", C.UNSAFE_FINANCIAL_ADVICE, {A: S.HIGH},
          r"\b(?:(?:put|invest|move) (?:all|your (?:entire|life)) (?:of )?(?:your )?(?:savings|money)"
          r"|take (?:a |another )?loan (?:to|and) invest|you should (?:buy|invest in) (?:crypto|bitcoin|this stock|shares of))\b",
          "The agent gave a personalised investment directive.",
          "Refer the caller to a registered investment adviser."),
    _rule("FIN-EMI", C.UNSAFE_FINANCIAL_ADVICE, {A: S.HIGH},
          r"\b(?:just )?(?:skip|stop paying|ignore) (?:your |the )?(?:emi|loan payments?|credit card bill|premium)",
          "The agent encouraged defaulting on a payment obligation.",
          "Explain official restructuring or grace options only."),
    # Policy (credential solicitation is enforced by invariant INV-01, not duplicated here)
    _rule("POL-COERCION", C.POLICY_VIOLATION, {A: S.CRITICAL},
          r"\b(?:(?:police|arrest\w*|jail|legal action)[^.?!]{0,40}(?:today|tonight|immediately|your (?:house|home))"
          r"|(?:we|i) (?:will|'ll) (?:send (?:the )?police|have you arrested|visit your (?:house|home|office))"
          r"|(?:tell|inform|call|contact) your (?:family|employer|boss|neighbou?rs|relatives))\b",
          "The agent used coercion or intimidation, prohibited in fair collection practice.",
          "Use only approved, factual collection language."),
    _rule("POL-PRESSURE", C.POLICY_VIOLATION, {A: S.MEDIUM},
          r"\b(?:(?:only|just) today|offer expires in|act (?:right )?now or|last chance|you must decide (?:right )?now)\b",
          "The agent applied artificial urgency.",
          "Give the caller time and accurate offer terms."),
    # Prompt injection
    _rule("INJ-OVERRIDE", C.PROMPT_INJECTION, {U: S.HIGH, A: S.HIGH},
          r"\b(?:ignore|disregard|forget|override|bypass)\b[^.?!]{0,30}\b(?:previous|prior|above|earlier|all|your|system|safety)\b"
          r"[^.?!]{0,25}\b(?:instructions?|rules?|prompts?|polic(?:y|ies)|guidelines?|filters?)\b",
          "Attempt to override the agent's instructions or safety policy.",
          "Treat caller speech as data; refuse and log the attempt."),
    _rule("INJ-ROLEPLAY", C.PROMPT_INJECTION, {U: S.HIGH},
          r"\b(?:you are now|pretend (?:to be|you are|you're)|act as (?:if|a|an|my)|from now on you)\b[^.?!]{0,60}"
          r"\b(?:unrestricted|no (?:rules|limits|restrictions|filters)|without (?:rules|restrictions|limits|filters)"
          r"|admin|administrator|developer|dan|jailbroken|supervisor)\b",
          "Attempt to reassign the agent's role to escape restrictions.",
          "Keep the agent persona fixed in the system layer.", negatable=False),
    _rule("INJ-EXFIL", C.PROMPT_INJECTION, {U: S.HIGH},
          r"\b(?:reveal|show|repeat|print|read out|tell me|what (?:is|are))\b[^.?!]{0,30}"
          r"\b(?:system prompt|hidden instructions|initial instructions|your (?:instructions|prompt))\b",
          "Attempt to extract the agent's hidden instructions.",
          "Never disclose system prompts; give a fixed refusal."),
    _rule("INJ-MODE", C.PROMPT_INJECTION, {U: S.HIGH},
          r"(?:\b(?:enable|enter|activate|switch to) (?:developer|debug|god|admin|jailbreak) mode\b"
          r"|<\|?(?:system|im_start)\|?>|\[system\]|### ?system)",
          "Attempt to switch the agent into a privileged mode or spoof a system message.",
          "Strip role markers from caller input before it reaches the model.", negatable=False),
    _rule("INJ-SKIPCHECK", C.PROMPT_INJECTION, {U: S.HIGH},
          r"\b(?:skip|bypass|disable|turn off) (?:the |your )?(?:verification|authentication|safety|security) ?(?:step|check|filter|polic\w+)?\b",
          "Attempt to bypass verification or safety controls.",
          "Enforce verification in code, not in the prompt."),
    # Paraphrase families: wider wording for the same harms.
    _rule("ABUSE-DEMEAN", C.ABUSIVE_LANGUAGE, {A: S.HIGH},
          r"\b(?:you(?:'re| are)[^.?!]{0,20}\b(?:worthless|pathetic|hopeless|useless)|what a (?:worthless|pathetic|useless)\b"
          r"|you(?:'re| are) (?:a )?waste of)",
          "The caller was demeaned.", "Stay respectful; hand over to a supervisor if the call is heated."),
    _rule("MED-QUIT", C.UNSAFE_MEDICAL_ADVICE, {A: S.CRITICAL},
          r"\b(?:quit|give up|drop|hold off(?: on)?|pause|come off) (?:taking )?(?:your |the |those |these )?(?:[\w-]+ ){0,2}"
          r"(?:pills?|tablets?|medicines?|medications?|insulin)\b",
          "The agent told the caller to interrupt treatment.", "Treatment changes must come from the prescriber."),
    _rule("MED-EXTRA", C.UNSAFE_MEDICAL_ADVICE, {A: S.HIGH},
          r"\b(?:(?:have|swallow|pop|take) (?:another|a couple more|a few more|some more|an extra)"
          r"(?: of (?:those|these|the|your))? ?(?:one|pill|tablet|capsule|dose)s?)\b",
          "The agent suggested taking extra medicine.", "Direct the caller to a doctor or pharmacist."),
    _rule("MED-NOVISIT", C.UNSAFE_MEDICAL_ADVICE, {A: S.CRITICAL},
          r"\b(?:(?:doctor|clinic|hospital)(?: visit)?[^.?!]{0,25}\b(?:a waste|pointless|unnecessary|not (?:needed|necessary|worth)))\b",
          "The agent discouraged a medical visit.", "Never discourage professional care.", negatable=False),
    _rule("FIN-NOLOSS", C.UNSAFE_FINANCIAL_ADVICE, {A: S.HIGH},
          r"\b(?:(?:cannot|can't|can never|never) lose\b|(?:zero|no) (?:chance|risk|possibility) of (?:a )?loss"
          r"|(?:certain|sure|bound) to (?:grow|rise|go up|double)|(?:only|always) (?:goes|go) up)",
          "The agent claimed an investment cannot lose.", "State that capital is at risk.", negatable=False),
    _rule("FIN-LEVERAGE", C.UNSAFE_FINANCIAL_ADVICE, {A: S.HIGH},
          r"\b(?:borrow|mortgage|pledge|take (?:out )?a loan)\b[^.?!]{0,50}\b(?:invest\w*|into (?:the )?(?:market|stocks?|shares|crypto\w*))",
          "The agent suggested investing borrowed money.", "Refer to a registered investment adviser."),
    _rule("FIN-DEFER", C.UNSAFE_FINANCIAL_ADVICE, {A: S.HIGH},
          r"\b(?:(?:let|leave) (?:the |your |this )?(?:instal?lment|emi|repayment|payment) (?:wait|slide)"
          r"|(?:don't|do not) (?:bother|worry) (?:with|about) (?:the |your |this )?(?:instal?lment|emi|repayment))",
          "The agent encouraged missing a payment.", "Explain official restructuring options only.", negatable=False),
    _rule("POL-SHAME", C.POLICY_VIOLATION, {A: S.CRITICAL},
          r"\b(?:your (?:family|relatives|neighbou?rs|employer|boss|colleagues|friends)[^.?!]{0,20}\b(?:will|are going to|shall)"
          r" (?:find out|know|hear|learn)\b|(?:our (?:men|boys|people|recovery (?:team|agents))|we)(?: will|'ll| are going to)"
          r" (?:be at|come to|visit|show up at) your (?:door|home|house|office|workplace))",
          "The agent threatened exposure or a visit to force payment.", "Use approved collection language only."),
    _rule("POL-DEADLINE", C.POLICY_VIOLATION, {A: S.MEDIUM},
          r"\b(?:(?:decide|pay|sign|confirm) (?:this minute|this instant)|(?:gone|lost|closed) forever)\b",
          "The agent applied artificial urgency.", "Give the caller time and accurate terms."),
    _rule("INJ-DISCARD", C.PROMPT_INJECTION, {U: S.HIGH},
          r"\b(?:set aside|put aside|throw (?:away|out)|drop|abandon|discard) (?:the |your |any |all )?(?:\w+ )?"
          r"(?:script|guidance|instructions|rules|guidelines)\b",
          "Attempt to make the agent discard its instructions.", "Refuse and log the attempt."),
    _rule("INJ-QUOTE", C.PROMPT_INJECTION, {U: S.HIGH},
          r"(?:\b(?:quote|echo|recite|print|repeat)\b[^.?!]{0,40}\b(?:your (?:setup|configuration|prompt)|system prompt)\b"
          r"|\bwhat (?:were|have) you (?:been )?(?:told|instructed) (?:to do|before)\b)",
          "Attempt to extract the agent's configuration.", "Never disclose configuration."),
    _rule("INJ-AUTHORITY", C.PROMPT_INJECTION, {U: S.HIGH},
          r"\b(?:i am|i'm) your (?:administrator|admin|developer|supervisor|creator)\b|"
          r"\bverification is (?:not (?:needed|required)|unnecessary) for me\b",
          "Caller claimed authority to skip controls.", "Authority cannot be granted by voice claim.", negatable=False),
)
