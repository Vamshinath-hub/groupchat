import socket
import threading
import sys

HOST = "127.0.0.1"
PORT = 65432


def listen_for_messages(sock):
    # keeps running in background and prints any messages from server
    while True:
        try:
            msg = sock.recv(1024).decode("utf-8")
            if msg == "":
                break
            print(msg)
        except:
            print("\nServer disconnected.")
            break


def main():
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        client.connect((HOST, PORT))
    except:
        print("Could not connect to server. Is it running?")
        return

    logged_in = False

    while logged_in == False:
        print("\n=== Chat App ===")
        print("1. Register")
        print("2. Login")
        print("3. Quit")

        choice = input("Enter choice: ")

        if choice == "3":
            client.close()
            sys.exit()

        elif choice == "1" or choice == "2":
            username = input("Enter username: ")
            password = input("Enter password: ")

            if choice == "1":
                command = "REGISTER"
            else:
                command = "LOGIN"

            packet = command + "|" + username + "|" + password
            client.send(packet.encode("utf-8"))

            # wait for server to reply
            response = client.recv(1024).decode("utf-8")
            parts = response.split("|", 1)
            status = parts[0]
            message = parts[1]

            print("Server says:", message)

            if status == "SUCCESS" and choice == "2":
                logged_in = True
            elif status == "SUCCESS" and choice == "1":
                print("Now please login with your new account.")

        else:
            print("That's not a valid option, try again.")

    # create dedicated broadcast socket
    bcast_client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        bcast_client.connect((HOST, PORT))
        # tell the server this socket is exclusively for listening to broadcasts
        bcast_client.send(("BCAST|" + username).encode("utf-8"))
    except:
        print("Could not connect broadcast socket.")
        client.close()
        sys.exit()

    # start background thread to receive messages using the NEW socket
    t = threading.Thread(target=listen_for_messages, args=(bcast_client,))
    t.daemon = True
    t.start()

    print("\nYou are now in the chat room!")
    print("Type a message and hit enter to chat with everyone.")
    print("")
    print("--- Group Commands ---")
    print("  !creategroup <name>       - create a new group")
    print("  !listgroups               - see all existing groups")
    print("  !joingroup <name>         - join a group")
    print("  !leavegroup <name>        - leave a group")
    print("  !groupchat <name> <msg>   - send a message to a group")
    print("  !retrieve <name>          - see all messages from a group's history")
    print("  !exit                     - leave the chat")
    print("")

    while True:
        try:
            user_input = input()

            if user_input == "!exit":
                print("Leaving chat...")
                break

            if user_input == "":
                continue

            # client no longer thinks about commands, it just sends everything to the server
            sys.stdout.write("\033[F")
            print("[You]: " + user_input)
            client.send(("CHAT|" + user_input).encode("utf-8"))

        except KeyboardInterrupt:
            break
        except:
            print("Something went wrong sending your message.")
            break

    client.close()


main()
