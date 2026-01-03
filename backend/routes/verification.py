from fastapi import APIRouter, HTTPException
from models.schemas import PrescriptionVerificationRequest, VerificationResponse, DrugInteraction, Alert
from utils.data_loader import get_data
import itertools
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


# In a real application, you would use the official Google AI client library
# import google.generativeai as genai
# genai.configure(api_key=os.environ["GEMINI_API_KEY"])

router = APIRouter()

def _check_drug_interactions(drug_names: list[str]) -> list[DrugInteraction]:
    """
    Internal function to check for interactions between a list of drugs.
    This is a simplified version of the logic in interactions.py for internal use.
    """
    interactions_df, name_to_id, id_to_name = get_data()
    
    drug_ids = [name_to_id.get(name.lower()) for name in drug_names]
    valid_ids = [drug_id for drug_id in drug_ids if drug_id]
    
    if len(valid_ids) < 2:
        return []

    found_interactions = []
    for id1, id2 in itertools.combinations(valid_ids, 2):
        interaction = interactions_df[
            ((interactions_df['Drug1 ID'] == id1) & (interactions_df['Drug2 ID'] == id2)) |
            ((interactions_df['Drug1 ID'] == id2) & (interactions_df['Drug2 ID'] == id1))
        ]
        
        if not interaction.empty:
            description = interaction.iloc[0]['Interaction']
            drug1_name = id_to_name.get(id1, id1)
            drug2_name = id_to_name.get(id2, id2)
            
            found_interactions.append(DrugInteraction(
                pair=sorted([drug1_name, drug2_name]),
                description=description
            ))
    return found_interactions

import json

@router.post("/verify-prescription/", summary="Verify a prescription using AI", response_model=VerificationResponse)
async def verify_prescription(request: PrescriptionVerificationRequest):
    """
    Receives a full prescription context, checks for drug-drug interactions,
    and uses a generative AI to provide a comprehensive safety analysis.
    """
    print(f"Received verification request for {len(request.drugs)} drugs")
    
    drug_names = [drug.name for drug in request.drugs]
    
    if len(drug_names) < 1:
        raise HTTPException(status_code=400, detail="Please provide at least one drug.")

    # Step 1: Check for internal drug-drug interactions
    interactions = _check_drug_interactions(drug_names)
    
    # Step 2: Deterministic evaluation based solely on internal dataset (no AI, no fuzzy matching)
    interactions_df, name_to_id, id_to_name = get_data()

    # Determine which drugs are recognized vs unknown (strict, no fuzzy)
    lower_to_original = {d.name.lower(): d.name for d in request.drugs}
    provided_lower = [d.name.lower() for d in request.drugs]
    unknown_drugs = [lower_to_original[n] for n in provided_lower if n not in name_to_id]

    alerts: list[Alert] = []

    # Add alerts for unknown drugs
    for unk in unknown_drugs:
        alerts.append(Alert(
            severity="advisory",
            message=f"Drug '{unk}' not found in the database; interactions cannot be checked.",
            recommendation="Use a recognized generic/brand name exactly as in the database."
        ))

    # Add alerts for known interactions found
    for intr in interactions:
        alerts.append(Alert(
            severity="critical",
            message=f"Interaction between {intr.pair[0]} and {intr.pair[1]}.",
            recommendation=f"Review therapy and consider alternatives. Details: {intr.description}"
        ))

    # Determine overall status
    if any(a.severity == "critical" for a in alerts):
        overall = "red"
    elif alerts:
        overall = "yellow"
    else:
        overall = "green"

    response = VerificationResponse(
        overall=overall,
        alerts=alerts,
        alternatives=None  # No AI suggestions; deterministic only
    )
    return response

