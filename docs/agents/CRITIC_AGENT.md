# Critic Agent

## Overview

The `CriticAgent` is the quality assurance agent of the framework. It leverages Claude's **vision capabilities** to analyze placement visualizations and provide human-like feedback. This agent is the cornerstone of the iterative refinement loop.

**Source File**: `agents/critic_agent.py`

---

## Key Innovation: Visual Feedback Loop

Unlike traditional placement tools that rely on numerical metrics alone, the Critic Agent:
1. **Sees** the placement visualization (PNG image)
2. **Answers** self-assessment questions
3. **Identifies** issues like a human engineer would
4. **Suggests** specific, actionable fixes
5. **Decides** whether to iterate or proceed

---

## Responsibilities

1. **Visual Analysis** - Analyze placement images using Claude's vision
2. **Self-Assessment** - Answer predefined quality questions
3. **Issue Identification** - Detect overlaps, misalignments, violations
4. **Improvement Suggestions** - Provide specific, actionable fixes
5. **Decision Making** - Determine next workflow step
6. **Quality Scoring** - Calculate placement quality metrics
7. **Group Refinement Suggestions** - Suggest merge/split operations

---

## Self-Assessment Questions

### Group Placement Questions

```python
GROUP_QUESTIONS = [
    "Does this group placement look like it was done by an expert floorplanning engineer?",
    "Are all groups placed within the core boundary?",
    "Is enough area allocated for each group?",
    "Is group connectivity considered (highly connected groups close together)?",
    "Are groups connected to IOs placed near the IO regions?",
]
```

### Group Refinement Questions

Asked after 2+ iterations to trigger structural changes:

```python
GROUP_REFINEMENT_QUESTIONS = [
    "Should any groups be MERGED? (e.g., small groups that are closely connected and adjacent)",
    "Should any groups be SPLIT? (e.g., groups too large to fit in available space)",
    "Should groups be REBALANCED? (e.g., similar groups with unequal sizes)",
]
```

### Macro Placement Questions

```python
MACRO_QUESTIONS = [
    "Does this macro placement look like it was done by an expert floorplanning engineer?",
    "Are all macros placed within the core boundary?",
    "Is there any overlap between macros?",
    "Is macro stacking done correctly to increase core area utilization?",
    "Are macros connected to IOs placed near the IO regions?",
    "Do macro pins face routing channels (not boundaries or other macros)?",
    "Is back-to-back stacking (R0+MY pairs) used correctly?",
    "Are there any small unusable areas (islands) created?",
]
```

---

## Decision Types

The Critic returns one of these decisions:

| Decision | Meaning | Next State |
|----------|---------|------------|
| `acceptable` | Placement is good enough | Proceed to next phase |
| `needs_iteration` | Fixable issues exist | Retry current phase |
| `needs_regrouping` | Structural changes needed | Go to REFINING_GROUPS |
| `needs_group_fix` | Macro issues require group changes | Go to PLACING_GROUPS |

---

## Quality Scoring System

When no overlaps exist, the Critic calculates a quality score (0-100):

### Metrics

| Metric | Weight | Description |
|--------|--------|-------------|
| **Symmetry** | 25% | Similar groups placed symmetrically |
| **Compactness** | 20% | Groups tightly packed, minimal dead space |
| **Alignment** | 15% | Group edges aligned with each other |
| **Whitespace** | 15% | Whitespace evenly distributed |
| **Tile Clustering** | 25% | Groups in correct tile quadrants |

### Quality Threshold

```python
quality_threshold = 75.0  # Minimum acceptable quality score

if quality_score < quality_threshold:
    decision = "needs_iteration"  # Iterate to improve quality
```

---

## Key Methods

### `execute()`

Main entry point:

```python
def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
    review_type = context.get("type", "macro")  # "group" or "macro"
    iteration = context.get("iteration", 1)
    max_iterations = context.get("max_iterations", 10)
    
    # Get visualization path
    viz_path = self.state_manager.get_visualization_path(review_type, iteration)
    
    if viz_path.exists():
        result = self._review_with_vision(
            review_type, viz_path, validation, iteration, max_iterations
        )
    else:
        result = self._review_from_data(...)  # Fallback
    
    return result
```

### `_review_with_vision()`

The core visual review method:

```python
def _review_with_vision(self, review_type, viz_path, validation, iteration, max_iterations):
    prompt = f"""You are the Critic Agent reviewing a {review_type} placement visualization.

## Self-Assessment Questions

Answer each question with YES or NO, followed by a brief explanation:
"""
    for i, q in enumerate(questions, 1):
        prompt += f"{i}. {q}\n"
    
    # Add overlap status
    if review_type == "group":
        overlap_count = self._count_group_overlaps(placements)
        if overlap_count > 0:
            prompt += f"""
## CRITICAL: Group Overlap Status
- **Group Overlaps: {overlap_count}**
- **THIS IS A CRITICAL ISSUE THAT MUST BE FIXED!**
"""
        else:
            # Add quality score information
            quality_score, breakdown = self._calculate_quality_score()
            prompt += f"\nQuality Score: {quality_score:.1f}/100\n"
    
    # Add history context
    prompt += "\n## Previous Iterations (what's already been tried)\n"
    for h in history:
        prompt += f"- Iteration {h['iteration']}: {h['issues']}\n"
    
    # Request decision
    prompt += """
Output your decision as the last line: DECISION: <decision>
"""
    
    response = self.invoke_with_image(prompt, str(viz_path))
    return self._parse_review_response(response, validation, review_type)
```

---

## Overlap Detection

### Group Overlaps

Edge-touching (0 overlap) is ignored with a threshold:

```python
def _count_group_overlaps(self, placements: list) -> int:
    """Count overlapping group bounding boxes (ignoring edge-touching)."""
    OVERLAP_EPSILON = 1.0  # Minimum overlap to count as real overlap
    overlaps = 0
    
    for i, p1 in enumerate(placements):
        for p2 in placements[i+1:]:
            ox = min(p1['urx'], p2['urx']) - max(p1['llx'], p2['llx'])
            oy = min(p1['ury'], p2['ury']) - max(p1['lly'], p2['lly'])
            
            if ox > OVERLAP_EPSILON and oy > OVERLAP_EPSILON:
                overlaps += 1
    
    return overlaps
```

### Actionable Overlap Details

```python
def _get_overlapping_groups(self, placements, limit=10) -> List[str]:
    """Get list of overlapping group pairs with actionable info."""
    for i, p1 in enumerate(placements):
        for p2 in placements[i+1:]:
            ox = min(p1['urx'], p2['urx']) - max(p1['llx'], p2['llx'])
            oy = min(p1['ury'], p2['ury']) - max(p1['lly'], p2['lly'])
            
            if ox > OVERLAP_EPSILON and oy > OVERLAP_EPSILON:
                overlapping_pairs.append(
                    f"{p1['id']} overlaps {p2['id']} by {ox:.0f}x{oy:.0f}um"
                )
    return overlapping_pairs
```

---

## Quality Score Calculation

### Symmetry Score

```python
def _calc_symmetry_score(self, placements, core_width, core_height) -> float:
    """Calculate how symmetric similar groups are placed."""
    # Group by component type (without tile prefix)
    component_groups = {}  # e.g., all "dcache_data" groups
    
    for each component type:
        calculate centroids of all groups
        check if they're symmetric about center:
            - X-mirror: same Y, opposite X
            - Y-mirror: same X, opposite Y  
            - Point symmetry: opposite both
    
    return 100 - (avg_error / 5)  # Normalize
```

### Compactness Score

```python
def _calc_compactness_score(self, placements, core_area) -> float:
    """Calculate how tightly packed the groups are."""
    total_group_area = sum(area of all placements)
    bounding_box_area = bbox of all placements combined
    
    compactness = total_group_area / bounding_box_area
    return min(100, compactness * 100)
```

### Tile Clustering Score

```python
def _calc_tile_clustering_score(self, placements, core_width, core_height) -> float:
    """Calculate how well groups are clustered in their tile quadrants."""
    tile_quadrants = {
        "y_0__x_0": (core_width * 0.75, core_height * 0.25),  # BR center
        "y_0__x_1": (core_width * 0.25, core_height * 0.25),  # BL center
        "y_1__x_0": (core_width * 0.75, core_height * 0.75),  # TR center
        "y_1__x_1": (core_width * 0.25, core_height * 0.75),  # TL center
    }
    
    for each placement:
        extract tile from group ID
        calculate distance to expected quadrant center
        normalize by core diagonal
    
    return 100 * (1 - avg_error)
```

---

## Response Parsing

### Decision Extraction

```python
def _parse_review_response(self, response, validation, review_type):
    # Extract decision
    if "DECISION:" in response:
        decision_line = [l for l in response.split("\n") if "DECISION:" in l]
        decision_text = decision_line[-1].split("DECISION:")[-1].strip().lower()
        
        if "needs_regrouping" in decision_text:
            decision = "needs_regrouping"
        elif "needs_iteration" in decision_text:
            decision = "needs_iteration"
        elif "needs_group_fix" in decision_text:
            decision = "needs_group_fix"
        else:
            decision = "acceptable"
```

### Merge/Split Extraction

```python
# Look for merge suggestions
if "merge" in line_lower and any(c in line_lower for c in ["+", "and", "with"]):
    merge_match = re.search(r'merge\s+(\w+)\s*(?:\+|and|with)\s*(\w+)', line_lower)
    if merge_match:
        merge_suggestions.append({
            "group1": merge_match.group(1),
            "group2": merge_match.group(2),
            "reason": line.strip()
        })
```

### Impossibility Detection

Detects when LLM says placement is physically impossible:

```python
impossibility_keywords = [
    "impossible", "cannot fit", "exceeds core", "too large to fit",
    "area exceeds", "physically impossible", "not enough space"
]

for keyword in impossibility_keywords:
    if keyword in response_lower and review_type == "group":
        decision = "needs_regrouping"
        merge_suggestions = self._suggest_merges_from_similar_groups()
```

---

## Output

### Return Value

```python
return {
    "decision": "needs_iteration",      # Decision for workflow
    "issues": ["CRITICAL: 5 overlaps"], # Top 3 issues for feedback
    "critical_issues": [...],           # All critical issues
    "minor_issues": [...],              # All minor issues
    "observations": ["Q1: YES - ..."],  # Question answers
    "suggestions": [...],               # Actionable fixes
    "quality_score": 68.5,              # 0-100 quality score
    "quality_breakdown": {...},         # Per-metric scores
    "merge_suggestions": [...],         # Groups to merge
    "split_suggestions": [...],         # Groups to split
    "raw_response": "..."               # Debug: truncated LLM response
}
```

### Suggestion Document

A markdown document is generated for each review:

```markdown
# Iteration 3: Group Placement Review

## Decision
**NEEDS_ITERATION**

## Critical Issues
- ❌ CRITICAL: 5 group overlaps must be resolved
- ❌ y_0__x_0_dcache_data overlaps y_0__x_0_icache_data by 50x30μm

## Quality Score: 68.5/100
| Metric | Score |
|--------|-------|
| Symmetry | ⚠️ 65 |
| Compactness | ✅ 82 |
| Alignment | ❌ 45 |
...

## Specific Recommendations
1. Move y_0__x_0_icache_data RIGHT by 60μm
2. Align dcache groups along common Y coordinate
```

---

## Usage Example

```python
critic = CriticAgent(state_manager, claude, config)

result = critic.execute({
    "type": "group",
    "iteration": 3,
    "max_iterations": 5
})

if result["decision"] == "acceptable":
    # Proceed to macro placement
    pass
elif result["decision"] == "needs_regrouping":
    # Merge/split groups
    merge_suggestions = result["merge_suggestions"]
else:
    # Iterate on placement with issues as feedback
    issues = result["issues"]
```
