"""Career suggestions are semantic similarities, never hiring probabilities."""
import re
import numpy as np


def key(value):
    return re.sub(r'\s+',' ',value.strip().casefold())


def profile_text(occupation):
    skills=[item['name'] for item in occupation['skills'][:12]]
    knowledge=[item['name'] for item in occupation['knowledge'][:5]]
    tasks=[item['description'] for item in occupation['tasks'][:3]]
    return '. '.join([occupation['title'],occupation['description'],
        'Skills: '+', '.join(skills), 'Knowledge: '+', '.join(knowledge),
        'Software: '+', '.join(occupation['software'][:12]),*tasks])


def similarities(student_vector,vectors):
    """Cosine similarity of the student with every occupation at once, in float64 like cosine_similarity (PLAN.md
    Phase 8: the one-by-one loop took 0.36 s a request and made 20 students at once wait up to 10 s)."""
    matrix=np.asarray(vectors,dtype=np.float64)
    student=np.asarray(student_vector,dtype=np.float64)
    if matrix.ndim!=2 or matrix.shape[1]!=student.shape[0]:
        raise ValueError('Vectors must have the same length.')
    norms=np.linalg.norm(matrix,axis=1)*np.linalg.norm(student)
    with np.errstate(divide='ignore',invalid='ignore'):
        values=np.where(norms>0,matrix@student/norms,0.0)
    return values


def describe(occupation,similarity,listed):
    requirements=list(dict.fromkeys([item['name'] for item in occupation['skills'][:12]]+occupation['software'][:12]))
    matched=[skill for skill in requirements if key(skill) in listed]
    gaps=[skill for skill in requirements if key(skill) not in listed]
    reasons=['Your saved resume was compared with this career’s description, skills and work activities.']
    reasons.append('Your resume lists: '+', '.join(matched[:5])+'.' if matched else
        'No direct listed-skill overlaps were found; this suggestion comes from semantic similarity.')
    return dict(code=occupation['code'],title=occupation['title'],description=occupation['description'],
        similarity=similarity,alignment_percent=round(max(0,min(1,similarity))*100,1),
        matched_skills=matched[:6],skills_to_explore=gaps[:6],reasons=reasons)


def rank_careers(student_vector,occupations,vectors,student_skills,limit):
    """Highest similarity first, ties by O*NET code; details are built only for the occupations returned."""
    listed={key(skill) for skill in student_skills}
    rounded=[round(float(value),6) for value in similarities(student_vector,vectors)]
    order=sorted(range(len(occupations)),key=lambda index:(-rounded[index],occupations[index]['code']))[:max(0,limit)]
    return [describe(occupations[index],rounded[index],listed) for index in order]
