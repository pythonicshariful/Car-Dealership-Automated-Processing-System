# simple_test.py
import requests
import json
import config

def simple_instagram_test():
    # HARDCODE YOUR VALUES HERE
    INSTAGRAM_BUSINESS_ID = config.instagram_business_id  # REPLACE THIS
    ACCESS_TOKEN = config.instagram_access_token  # REPLACE THIS  
    IMAGE_URL = "https://scontent.fdac41-1.fna.fbcdn.net/v/t39.30808-6/587231892_2343899286054128_4942072825323153359_n.jpg?_nc_cat=110&ccb=1-7&_nc_sid=833d8c&_nc_eui2=AeEJn2Nc3oM36W5x34bQbcXsuvAzWsvsng668DNay-yeDrYOISPQSf3JkLc6Cop8Xhzc9kSObaEi_3IWZye0VMZi&_nc_ohc=tJWGtU0S3fkQ7kNvwHN8l45&_nc_oc=AdnBv2vj3D8WUpWxf8njv6D0Xuskfc88PgoG4laWBWxaODBFWbqI042R8C9_7pBX7iM&_nc_zt=23&_nc_ht=scontent.fdac41-1.fna&_nc_gid=LMeTYN74ulp1PSh3GM0JVA&oh=00_AfiSKcSdgliII7p6u4z0YWrL9B9nQglZTcgBGq3tZefy7w&oe=692D2036"  # Public test image
    
    print("🧪 Simple Instagram Test")
    print(f"Business ID: {INSTAGRAM_BUSINESS_ID}")
    print(f"Image URL: {IMAGE_URL}")
    
    # Step 1: Create media
    create_url = f"https://graph.facebook.com/v19.0/{INSTAGRAM_BUSINESS_ID}/media"
    create_data = {
        "image_url": IMAGE_URL,
        "caption": "🚗 Test post from our Auto system! #Auto #Test #Autohaus"
    }
    
    print(f"\n📤 Creating media...")
    response = requests.post(create_url, data=create_data, params={"access_token": ACCESS_TOKEN})
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    
    if response.status_code == 200:
        creation_id = response.json()["id"]
        print(f"✅ Creation ID: {creation_id}")
        
        # Step 2: Publish
        publish_url = f"https://graph.facebook.com/v19.0/{INSTAGRAM_BUSINESS_ID}/media_publish"
        publish_data = {"creation_id": creation_id}
        
        print(f"\n📤 Publishing...")
        publish_response = requests.post(publish_url, data=publish_data, params={"access_token": ACCESS_TOKEN})
        print(f"Status: {publish_response.status_code}")
        print(f"Response: {publish_response.json()}")
        
        if publish_response.status_code == 200:
            print("🎉 Instagram post published successfully!")
        else:
            print("❌ Publishing failed")
    else:
        print("❌ Media creation failed")

if __name__ == "__main__":
    simple_instagram_test()