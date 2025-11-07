# services/gemini_wikipedia.py
import google.generativeai as genai
from config import GEMINI_WIKI_KEY
import requests

def get_place_summary_with_gemini(place_name, place_details=None):
    """
    Generate a Wikipedia-style summary for a place using Gemini API
    """
    if not GEMINI_WIKI_KEY:
        return "No information available."
    
    try:
        # Configure Gemini with the Wikipedia key
        genai.configure(api_key=GEMINI_WIKI_KEY)
        
        # Create the model
        model = genai.GenerativeModel('gemini-2.0-flash')
        
        # Enhanced prompt for better accuracy
        prompt = f"""
        Generate a comprehensive, factual summary about the place: {place_name}
        
        IMPORTANT: Provide accurate, factual information. If you're not certain about specific details, 
        focus on general characteristics of this type of place rather than making up specific facts.
        
        Structure your response with:
        1. Introduction and type of place
        2. What visitors can typically expect
        3. General significance or features
        4. Practical information for tourists
        
        If this appears to be a specific well-known landmark, provide historical/cultural context.
        If it's a business or generic place, describe the typical experience.
        
        Keep it informative, factual, and around 150-200 words. Use a neutral, encyclopedic tone.
        """
        
        # Add available details for context
        if place_details:
            details_text = f"""
            Available details:
            - Types: {', '.join(place_details.get('types', [])) if place_details.get('types') else 'Not specified'}
            - Rating: {place_details.get('rating', 'Not rated')}
            - Address: {place_details.get('formatted_address', 'Address not available')}
            """
            prompt += details_text
        
        response = model.generate_content(prompt)
        
        if response.text:
            # Clean up the response
            summary = response.text.strip()
            # Remove any markdown formatting if present
            summary = summary.replace('**', '').replace('*', '')
            return summary
        else:
            return f"Information about {place_name} is not currently available."
            
    except Exception as e:
        print(f"Gemini Wikipedia error: {e}")
        return "Unable to fetch information at this time. Please try again later."