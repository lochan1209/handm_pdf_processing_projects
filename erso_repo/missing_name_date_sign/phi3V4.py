from io import BytesIO
import base64
from shared_code.utils import phi3_vision_predict
 
    
 
def ask_phy3 (image, question):
    buffered = BytesIO()
    image.save(buffered, format='PNG')
    img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
 
 
    #prompt = "<|image_1|> Does any word in the image has a strikethrough. Strikethrough means the word has a line passing through it?"
 
    input = {
        "input_data": 
        {
            "inputs": {
                "messages": [
                    {
                        "role": "user",
                        "content": f"<|image_1|> {question}"
                    }
                ],
                "image": img_str,
                "doc_type": 'image'
            }
        }
    }
 
 
    preds = phi3_vision_predict(input)
    return(preds)
    # preds = json.loads(json.loads(preds))