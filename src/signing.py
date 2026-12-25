"""Arvox's update signature: the public key and the check. No extra library is needed."""
import hashlib
import json

# The public half of Arvox's update key. The private half never leaves the developer's PC, so even someone who took over the GitHub
# account could not make Arvox install anything: an update.json without a good signature is refused.
SIGN_N = int("B860ED79F141C07C1325653DCC230E07DD0ADA3B35848D1F2E3D57D678B829EAA9D248D31C60580A5C87E7D1CA0C6FF845CEE84E527EC1D0825B6598E4A360A0652E4E66FC5A8BB998CD4B0BD07E04ABDE7E4C0E66B393ED2BAC0342DA0E7862830D0980D2846F2213439BBF8AA3779AA795B5A77750F1D5CFDCBB54DA64C28879179CDEF4D2ED005084113566770BE1E9CACD3B1FB7CA417A93EE3C0BAFD93C73A72D0E8C1F2EFE57C0620466366C13D3182A22BD68CB377773432EDBDDD542C1618DC5CBD22C0FF71743D71B385FCE58E98CA835D56CD2A284419968D6E81A0103AE36CA9C199BF917751C5F239427491CAB7562A886AAEDC913890CD9314CC4C22BF88093AF636EC3AFED3ABB62C2011008E6EFC705E76611D2786E59B5A4814154C090D1C316012F07AEE39614FAF259F797E855F4172F8A928FF1F4AD5972B7820282BE92DA7F6F97986DAFE6C423E3C77C89C9C448814B4114B286D423DBF781B3FCD9640A735F2814C2FA041F0262C35467C2ED581F89FC851F721FB9", 16)
SIGN_E = 65537


def signed(new):
    """True when update.json was signed with Arvox's private key (RSA, SHA-256, PKCS#1 v1.5), checked here without any extra library."""
    import hmac
    try: sig = int(str(new.get("sig", "")), 16)
    except ValueError: return False
    size = (SIGN_N.bit_length() + 7) // 8
    if not 0 < sig < SIGN_N: return False
    data = json.dumps({k: v for k, v in new.items() if k != "sig"}, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    prefix = bytes.fromhex("3031300d060960864801650304020105000420")
    want = b"\x00\x01" + b"\xff" * (size - 3 - len(prefix) - 32) + b"\x00" + prefix + hashlib.sha256(data).digest()
    return hmac.compare_digest(pow(sig, SIGN_E, SIGN_N).to_bytes(size, "big"), want)
