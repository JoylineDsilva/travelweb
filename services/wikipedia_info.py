
import requests
import wikipedia

def get_historical_info(place_name):
    """
    Fetch historical information about a place from Wikipedia
    """
    try:
        # Try to get a summary from Wikipedia
        summary = wikipedia.summary(place_name, sentences=3)
        return summary
    except wikipedia.exceptions.DisambiguationError as e:
        # If there's a disambiguation, try the first option
        try:
            summary = wikipedia.summary(e.options[0], sentences=3)
            return summary
        except:
            return f"I found information about {place_name} but couldn't retrieve a concise summary."
    except wikipedia.exceptions.PageError:
        return f"Sorry, I couldn't find detailed information about {place_name} on Wikipedia."
    except:
        return f"Sorry, I encountered an error while searching for information about {place_name}."
import wikipediaapi

def get_wikipedia_info(place_name):
    """
    Fetch Wikipedia information for a place
    """
    wiki_wiki = wikipediaapi.Wikipedia(
        language='en',
        user_agent="TravelAssistantApp/1.0 (joyline@example.com)"
    )
    
    if not place_name:
        return {"summary": "No information available.", "url": ""}
    
    try:
        wiki_page = wiki_wiki.page(place_name)
        if wiki_page.exists():
            return {
                "summary": wiki_page.summary[:500] + "..." if len(wiki_page.summary) > 500 else wiki_page.summary,
                "url": wiki_page.fullurl
            }
        else:
            return {"summary": "No Wikipedia information found for this place.", "url": ""}
    except Exception as e:
        print("Wikipedia error:", e)
        return {"summary": "Error fetching Wikipedia information.", "url": ""}
