import re
from langdetect import detect_langs
from langdetect import DetectorFactory
import pandas as pd
import spacy # Not extensive use of spacy in this program. Does not effect efficiency. no need to create endpoint
import nltk
from nltk.stem import PorterStemmer
import validators
from lang_detect_check.A_all_erso_orchestration_output_dict import print_orchestration_output
import time
import logging
 
 
 
# --- I had to add this section because they need us to verify which word(s) are detecting non-english
def verify_language_by_word(words, nlp, nltk_vocab, stemmer, eng_word_percent_threshold: int):
    #words.append("sdfsf")
    total_words = len(words)
    non_eng_word_count = 0
    non_eng_word_list = []
    for word in words:
        tokenized_word = nlp(word)[0]
        org_word = word
        lemma_word = tokenized_word.lemma_
        stemmed_word = stemmer.stem(org_word)
        if org_word.lower() not in nltk_vocab and lemma_word.lower() not in nltk_vocab and stemmed_word.lower() not in nltk_vocab:
            non_eng_word_count = non_eng_word_count + 1
            non_eng_word_list.append(org_word)
        
    lang_ratio = non_eng_word_count*100/total_words
    non_eng_word_list = list(set(non_eng_word_list)) #unique list
    if lang_ratio > 100 - eng_word_percent_threshold:
        #I'm going to return just the top 5 non-english words - otherwise things will get crowded
        non_eng_list_5_words = (lambda non_eng_word_list: non_eng_word_list if len(non_eng_word_list) <= 5 else non_eng_word_list[:5])(non_eng_word_list)
        #print(non_eng_list_5_words)
        return [True, ", ".join(non_eng_list_5_words)]  
    else: return [False, []]
 
 
 
 
def is_alphanumeric(word: str) -> bool:
    #print([char for char in word])
    return (any(char in '1234567890' for char in word))
 
 
def remove_special_characters(text):
    return ''.join(filter(lambda char: char.isalpha() or char.isspace(), text))
 
 
 
def convert_text_into_clean_words(page_text):
    underscore_hyphen = r'[_-]'
 
    # this covers: words with no [_-], no alphaNumeric, no URL
    # get_text_from_page returns text after removing all box-drawing characters
    words = [word for word in re.split(r'[\s\n]+',page_text) if not bool(re.findall(underscore_hyphen, word)) and not is_alphanumeric(word) and not validators.url(word)]
 
    # this will remove all sorts of symbols from the text, even if not related to words
    # Had to put < 25 condition because some words are e.g., asasdfsgfsfgsgsfgsdfgsdfgsdfgsdfg.........asdssfsfsd...
    words = [word for word in re.split(r'[\s\n]+',remove_special_characters(" ".join(words))) if len(word) >= 5 and len(word) < 25]
    
    #words = remove_nouns(", ".join(words)) # remove_nouns cannot be used. It needs spacy tokenization. all foreign words are noun to "en_core_web_sm"
    #print([word for word in words if len(word) >= 5 and len(word) < 25])
 
    return [word for word in words if len(word) >= 5 and len(word) < 25]
 
 
 
def detect_language(text):
    DetectorFactory.seed = 40
    try:
        langs = detect_langs(text)
        return(langs)
    except: return None
 
 
def create_english_vocab(path, vocab_excel_file, user_extended_vocab=False):
    nltk.download('words')
    org_vocab = set(w.lower() for w in nltk.corpus.words.words())
    if user_extended_vocab:
        new_word_file = pd.read_excel(path + vocab_excel_file)
        new_word_list = set(new_word_file.iloc[:,0].str.lower())
        return org_vocab.union(new_word_list)
    else: return org_vocab
 
 
 
def main(metadata: dict) -> dict:
    
    start_time = time.time()
 
    logging.info(f"Language Detection check started for file {metadata['blobName']}")
 
    page_count = metadata["page_count"]
    #blob_name = metadata["blobName"]
 
    DetectorFactory.seed = 40
    eng_word_percent_threshold = 25 # is we have less english words than this value, then page is not-English (not translated)
 
    lang_code_dict = {
    "af": "Afrikaans",
    "ar": "Arabic",
    "bg": "Bulgarian",
    "bn": "Bengali",
    "ca": "Catalian",
    "cs": "Czech",
    "cy": "Welsh",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spainish",
    "et": "Estonian",
    "fa": "Parsian",
    "fi": "Finish",
    "fr": "French",
    "gu": "Gujarati",
    "he": "Hebrew",
    "hi": "Hindi",
    "hr": "Croatian",
    "hu": "Hungarian",
    "id": "Indonesian",
    "it": "Italian",
    "ja": "Japanese",
    "kn": "Kannada",
    "ko": "Korean",
    "lt": "Lithuanian",
    "lv": "Latvian",
    "mk": "Macedonian",
    "ml": "Malayalam",
    "mr": "Marathi",
    "ne": "Nepali",
    "nl": "Dutch",
    "no": "Norwegian",
    "pa": "Punjabi",
    "pl": "Polish",
    "pt": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "sk": "Slovak",
    "sl": "Slovenian",
    "so": "Somali",
    "sq": "Albanian",
    "sv": "Swidish",
    "sw": "Swahili",
    "ta": "Tamil",
    "te": "Telugu",
    "th": "Thai",
    "tl": "Tagalog",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "vi": "Vietnamese",
    "zh-cn": "Chinese (Simplified)",
    "zh-tw": "Chinese (Traditional)"
    }
 
    # nlp = spacy.load("en_core_web_sm")
    nlp = spacy.load("./lang_detect_check/en_core_web_sm/en_core_web_sm-3.7.1")
    nltk_vocab = create_english_vocab(path=r'\\',
                                      vocab_excel_file="new_words.xlsx",
                                      user_extended_vocab=False) # this may effect accuracy. Make this true after integration test
    #print(nltk_vocab)
    stemmer = PorterStemmer()
 
 
    exclusion_pages = [] # Pages with non-English
    text = None
    ignore_pages =  metadata['illegible_pages'] 
    if(metadata['is_meh']):
        ignore_pages.extend(metadata['meh_drawing_pages'])
    for page_num in range(1, page_count+1):
        if(page_num not in ignore_pages):
            page_text = metadata[f'page{page_num}']['page_content']
            words = convert_text_into_clean_words(page_text)
            text = " ".join(words)
            DetectorFactory.seed = 40
            detected_langs = detect_language(text)
            #print(page_num + 1, text)
            if len(text) < 1:
                verified_top_language = None # Row 180: Changed top_language to verified_top_language (bug fix: 09/30/2024)
            elif detected_langs is not None:
                top_language = [(lang.lang, lang.prob) for lang in detected_langs if lang.prob == max([lang.prob for lang in detected_langs])]
                #print(top_language[0])
                if top_language[0][0] not in ['en']:
                    verified_language = verify_language_by_word(words, nlp, nltk_vocab, stemmer, eng_word_percent_threshold=eng_word_percent_threshold)
                    if not verified_language[0]:
                        verified_top_language = [("English", "")]
                    else: verified_top_language = [(lang_code_dict[top_language[0][0]], verified_language[1])]
                else: verified_top_language = [("English", "")]
            elif detected_langs is None: # Row 190: Fixed type from detect_langs to detected_langs (bug fix: 09/30/2024)
                verified_top_language = None
            else: verified_top_language = None
 
            if verified_top_language is not None:
                #print(page_num + 1, top_language[0][0])
                if verified_top_language[0][0] == "English":
                    pass
                else: 
                    exclusion_pages.append(page_num)
            # RISK: I'm calling the page "Pass" if the metadata insn't able to detect Chinese and other scripts
            else:
                pass
            #print(page_num + 1, eng_or_not)
        
          
   
    pg_check_result = {}
    if len(exclusion_pages) == 0:
        pg_check_result =   {
                    "name": "Language Detection",
                    "comment": "",
                    "commentGrading": "Major",
                    "documentReference": "Page",
                    "documentReferenceValue": "",
                    "commentVisibility": "Public",
                    "commentStatus": "Open"
        }
    else:
        pg_check_result = print_orchestration_output(
            name="Language Detection", 
            comment='Pages have been identified as Non-English.', 
            commentGrading='Major', 
            documentReference='Page', 
            defective_page_list=exclusion_pages, 
            commentVisibility='Public', 
            commentStatus='Open'
        )
    
 
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Language Detection check completed for file {metadata['blobName']} in {tot_time} seconds.")
    pg_check_result['time'] = tot_time
 
    return pg_check_result