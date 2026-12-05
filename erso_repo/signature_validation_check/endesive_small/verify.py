# *-* coding: utf-8 *-*
from signature_validation_check.endesive_small import verifier
 
 
def verify(pdfdata, certs=None, systemCertsPath=None):
    results = []
    n = pdfdata.find(b"/ByteRange")
 
    error_loop = 0
    while n != -1:
        start = pdfdata.find(b"[", n)
        stop = pdfdata.find(b"]", start)
        assert n != -1 and start != -1 and stop != -1
        br = [int(float(i)) for i in pdfdata[start + 1 : stop].split()]
        # br = [int(i, 10) for i in pdfdata[start + 1 : stop].split()]
        contents = pdfdata[br[0] + br[1] + 1 : br[2] - 1]
        #print(contents)
        ##### error handling added by Amartya #####
        
        try:
            bcontents = bytes.fromhex(contents.decode("utf8"))
        except:
            results.append((False, False, False))
            #print(br[2] + br[3])
            n = pdfdata.find(b"/ByteRange", br[2] + br[3])
            #print(n)
 
            error_loop = error_loop + 1
            #print(error_loop)
            if error_loop > 500:
                break
            else: continue
            
 
        #print(bcontents)
        data1 = pdfdata[br[0] : br[0] + br[1]]
        data2 = pdfdata[br[2] : br[2] + br[3]]
        signedData = data1 + data2
        #print(signedData)
        #print(n)
        ##### If statement added by Amartya #####
        if bcontents == b'':
            results.append((False, False, False))
            #print(br[2] + br[3])
            n = pdfdata.find(b"/ByteRange", br[2] + br[3])
            continue
        
        result = verifier.verify(bcontents, signedData, certs, systemCertsPath)
        results.append(result)
        n = pdfdata.find(b"/ByteRange", br[2] + br[3])
    return results