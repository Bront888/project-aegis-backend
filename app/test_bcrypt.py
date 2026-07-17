import bcrypt

password = b"hello123"

hashed = bcrypt.hashpw(password, bcrypt.gensalt())
print(hashed)