import socket
import threading
import json
import os
import random

HOST = "127.0.0.1"
PORT = 65432
CREDENTIALS_FILE = "users.json"
GROUPS_FILE = "groups.json"

file_lock = threading.Lock()
groups_lock = threading.Lock()


# load users from file when server starts
def load_users():
    if os.path.exists(CREDENTIALS_FILE):
        f = open(CREDENTIALS_FILE, "r")
        data = json.load(f)
        f.close()
        print("loaded users from file")
        return data
    else:
        print("no users file found, starting fresh")
        return {}


def save_users(users_dict):
    # make sure two threads dont write at the same time
    with file_lock:
        with open(CREDENTIALS_FILE, "w") as f:
            json.dump(users_dict, f)


# load groups from file when server starts
def load_groups():
    if os.path.exists(GROUPS_FILE):
        f = open(GROUPS_FILE, "r")
        data = json.load(f)
        f.close()
        print("loaded groups from file")
        return data
    else:
        print("no groups file found, starting fresh")
        return {}


def save_groups(groups_dict):
    # same idea as save_users, dont want two threads writing at once
    groups_lock.acquire()
    f = open(GROUPS_FILE, "w")
    json.dump(groups_dict, f)
    f.close()
    groups_lock.release()


users_db = load_users()
groups_db = load_groups()

# this dict maps each username to their socket connection
# so we always know exactly who is connected at any time
active_connections = {}


def broadcast(message, sender_name):
    # send message to everyone except the person who sent it
    for user in list(active_connections.keys()):
        if user != sender_name:
            try:
                # explicitly route to the receive socket
                bcast_sock = active_connections[user].get("recv_socket")
                if bcast_sock:
                    print("Sending group message to", user)
                    bcast_sock.send(message.encode("utf-8"))
            except Exception as e:
                print(f"Failed to send to {user}: {e}")


def broadcast_to_group(message, group_name, sender_name):
    if group_name not in groups_db:
        return
    members = groups_db[group_name]["members"]
    for member in members:
        if member != sender_name and member in active_connections:
            try:
                user_table_entry = active_connections[member]
                data_socket = user_table_entry.get("recv_socket")
                if data_socket:
                    data_socket.send(message.encode("utf-8"))
            except Exception as e:
                print("Could not send group message to", member, ":", e)


def handle_client(conn, addr):
    print("new connection from", addr)
    logged_in_user = None

    while True:
        try:
            data = conn.recv(1024).decode("utf-8")
        except ConnectionResetError:
            # handles if the user force-quits the terminal
            break
        except Exception as e:
            print("Error receiving data from", addr, ":", e)
            break

        if not data:
            break

        parts = data.split("|", 2)
        command = parts[0]

        if command == "REGISTER":
            username = parts[1]
            password = parts[2]

            if username in users_db:
                conn.send("FAIL|Username already taken.".encode("utf-8"))
            else:
                users_db[username] = password
                save_users(users_db)
                msg = "SUCCESS|Registered! You can now login."
                conn.send(msg.encode("utf-8"))
                print(username, "just registered")

        elif command == "LOGIN":
            username = parts[1]
            password = parts[2]

            if username in users_db:
                # check if password matches
                if users_db[username] == password:
                    logged_in_user = username

                    # initialize the 3-column table structure here
                    active_connections[username] = {
                        "cmd_socket": conn,
                        "recv_socket": None,
                    }

                    reply = "SUCCESS|Welcome back, " + username + "!"
                    conn.send(reply.encode("utf-8"))
                    print(username, "logged in (Command Socket connected)")
                else:
                    conn.send("FAIL|Wrong password.".encode("utf-8"))
            else:
                conn.send("FAIL|Username not found.".encode("utf-8"))

        # intercept the new Broadcast Socket connection
        elif command == "BCAST":
            username = parts[1]
            logged_in_user = username

            # add the receive socket to the existing table entry
            if username in active_connections:
                active_connections[username]["recv_socket"] = conn
                print(username, "(Broadcast Socket connected)")
            else:
                print("Error: BCAST tried to connect before LOGIN for", username)

        elif command == "CHAT":
            if logged_in_user == None:
                conn.send("FAIL|You are not logged in.".encode("utf-8"))
            else:
                message = parts[1]

                # fetch the correct listening socket to reply to the user
                recv_sock = active_connections[logged_in_user].get("recv_socket")
                if not recv_sock:
                    recv_sock = conn  # Fallback just in case

                # server now intercepts and parses the group commands
                if message.startswith("!creategroup "):
                    group_name = message[len("!creategroup ") :]
                    if group_name == "":
                        recv_sock.send(
                            "[Server]: Please provide a group name. Example: !creategroup mygroup".encode(
                                "utf-8"
                            )
                        )
                    elif group_name in groups_db:
                        recv_sock.send(
                            (
                                "[Server]: A group called '"
                                + group_name
                                + "' already exists."
                            ).encode("utf-8")
                        )
                    else:
                        groups_db[group_name] = {
                            "owner": logged_in_user,
                            "members": [logged_in_user],
                            "history": [],
                        }
                        save_groups(groups_db)
                        recv_sock.send(
                            (
                                "[Server]: Group '"
                                + group_name
                                + "' has been created! You are the owner and have been added to it."
                            ).encode("utf-8")
                        )
                        print(logged_in_user, "created group", group_name)

                elif message == "!listgroups":
                    if len(groups_db) == 0:
                        recv_sock.send(
                            "[Server]: No groups exist yet. Use !creategroup to make one!".encode(
                                "utf-8"
                            )
                        )
                    else:
                        group_list = "[Server]: Here are all the groups:\n"
                        for g in groups_db:
                            owner = groups_db[g]["owner"]
                            member_count = len(groups_db[g]["members"])
                            group_list = (
                                group_list
                                + "  - "
                                + g
                                + " (owner: "
                                + owner
                        
                                + ")\n"
                            )
                        recv_sock.send(group_list.encode("utf-8"))

                elif message.startswith("!joingroup "):
                    group_name = message[len("!joingroup ") :]
                    if group_name == "":
                        recv_sock.send(
                            "[Server]: Please provide a group name. Example: !joingroup mygroup".encode(
                                "utf-8"
                            )
                        )
                    elif group_name not in groups_db:
                        recv_sock.send(
                            (
                                "[Server]: No group called '"
                                + group_name
                                + "' exists. Use !listgroups to see all groups."
                            ).encode("utf-8")
                        )
                    elif logged_in_user in groups_db[group_name]["members"]:
                        recv_sock.send(
                            (
                                "[Server]: You are already a member of '"
                                + group_name
                                + "'."
                            ).encode("utf-8")
                        )

                        # send history even if they are already a member (e.g. after a server restart)
                        history = groups_db[group_name].get("history", [])
                        if len(history) > 0:
                            history_msg = (
                                "\n--- Last "
                                + str(len(history))
                                + " messages in "
                                + group_name
                                + " ---"
                            )
                            for past_msg in history:
                                history_msg += past_msg
                            recv_sock.send(history_msg.encode("utf-8"))

                    else:
                        groups_db[group_name]["members"].append(logged_in_user)
                        save_groups(groups_db)
                        recv_sock.send(
                            (
                                "[Server]: You joined the group '" + group_name + "'!"
                            ).encode("utf-8")
                        )
                        print(logged_in_user, "joined group", group_name)

                        # fetch and send the message history for new joins
                        history = groups_db[group_name].get("history", [])
                        if len(history) > 0:
                            history_msg = (
                                "\n--- Last "
                                + str(len(history))
                                + " messages in "
                                + group_name
                                + " ---"
                            )
                            for past_msg in history:
                                history_msg += past_msg
                            recv_sock.send(history_msg.encode("utf-8"))

                elif message.startswith("!leavegroup "):
                    group_name = message[len("!leavegroup ") :]
                    if group_name == "":
                        recv_sock.send(
                            "[Server]: Please provide a group name. Example: !leavegroup mygroup".encode(
                                "utf-8"
                            )
                        )
                    elif group_name not in groups_db:
                        recv_sock.send(
                            (
                                "[Server]: No group called '" + group_name + "' exists."
                            ).encode("utf-8")
                        )
                    elif logged_in_user not in groups_db[group_name]["members"]:
                        recv_sock.send(
                            (
                                "[Server]: You are not a member of '"
                                + group_name
                                + "'."
                            ).encode("utf-8")
                        )
                    else:
                        # Remove the user from the members list
                        groups_db[group_name]["members"].remove(logged_in_user)

                        # check if the person leaving is the owner
                        if groups_db[group_name]["owner"] == logged_in_user:
                            # if there are still members left, pick a random new owner
                            if len(groups_db[group_name]["members"]) > 0:
                                new_owner = random.choice(
                                    groups_db[group_name]["members"]
                                )
                                groups_db[group_name]["owner"] = new_owner
                                print(
                                    f"Ownership of {group_name} transferred to {new_owner}"
                                )
                            else:
                                del groups_db[group_name]
                                pass

                        save_groups(groups_db)
                        recv_sock.send(
                            (
                                "[Server]: You have left the group '"
                                + group_name
                                + "'."
                            ).encode("utf-8")
                        )
                        print(logged_in_user, "left group", group_name)

                elif message.startswith("!groupchat "):
                    rest = message[len("!groupchat ") :]
                    if " " not in rest:
                        recv_sock.send(
                            "[Server]: Please provide a group name and a message. Example: !groupchat mygroup hello everyone!".encode(
                                "utf-8"
                            )
                        )
                    else:
                        group_name = rest.split(" ", 1)[0]
                        group_msg = rest.split(" ", 1)[1]

                        if group_name not in groups_db:
                            recv_sock.send(
                                (
                                    "[Server]: Group '"
                                    + group_name
                                    + "' does not exist."
                                ).encode("utf-8")
                            )
                        elif logged_in_user not in groups_db[group_name]["members"]:
                            recv_sock.send(
                                (
                                    "[Server]: You are not a member of '"
                                    + group_name
                                    + "'. Join it first with !joingroup "
                                    + group_name
                                ).encode("utf-8")
                            )
                        else:
                            full_msg = (
                                "\n["
                                + group_name
                                + "] ["
                                + logged_in_user
                                + "]: "
                                + group_msg
                            )
                            broadcast_to_group(full_msg, group_name, logged_in_user)

                            with open(group_name + ".txt", "a", encoding="utf-8") as f:
                                f.write(full_msg)

                            groups_db[group_name]["history"].append(full_msg)

                            if len(groups_db[group_name]["history"]) > 10:
                                groups_db[group_name]["history"].pop(0)

                            save_groups(groups_db)

                elif message.startswith("!retrieve "):
                    group_name = message[len("!retrieve ") :]
                    if group_name == "":
                        recv_sock.send(
                            "[Server]: Please provide a group name. Example: !retrieve mygroup".encode(
                                "utf-8"
                            )
                        )
                    elif group_name not in groups_db:
                        recv_sock.send(
                            (
                                "[Server]: Group '" + group_name + "' does not exist."
                            ).encode("utf-8")
                        )
                    elif logged_in_user not in groups_db[group_name]["members"]:
                        recv_sock.send(
                            (
                                "[Server]: You are not a member of '"
                                + group_name
                                + "'."
                            ).encode("utf-8")
                        )
                    else:
                        file_name = group_name + ".txt"
                        if os.path.exists(file_name):
                            with open(file_name, "r", encoding="utf-8") as f:
                                all_msgs = f.read()

                            if all_msgs.strip():
                                header = (
                                    "\n--- All messages from beginning in "
                                    + group_name
                                    + " ---\n"
                                )
                                recv_sock.send((header + all_msgs).encode("utf-8"))
                            else:
                                recv_sock.send(
                                    (
                                        "[Server]: No messages found in '"
                                        + group_name
                                        + "' yet."
                                    ).encode("utf-8")
                                )
                        else:
                            recv_sock.send(
                                (
                                    "[Server]: No messages found in '"
                                    + group_name
                                    + "' yet."
                                ).encode("utf-8")
                            )

                else:
                    # if it doesn't start with a command, it's a regular chat message
                    full_msg = "\n[" + logged_in_user + "]: " + message
                    broadcast(full_msg, logged_in_user)

        else:
            print("unknown command received:", command)

    # cleanup when user disconnects
    if logged_in_user != None and logged_in_user in active_connections:
        user_sockets = active_connections[logged_in_user]

        if user_sockets.get("recv_socket") == conn:
            print(logged_in_user, "broadcast socket disconnected")
            # if the broadcast socket dies, we can clean up the whole user session
            del active_connections[logged_in_user]
        elif user_sockets.get("cmd_socket") == conn:
            print(logged_in_user, "command socket disconnected")
            # if the command socket dies, we also clean up
            if logged_in_user in active_connections:
                del active_connections[logged_in_user]

    conn.close()


def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(5)
    print("server running on port", PORT)

    while True:
        conn, addr = server.accept()
        t = threading.Thread(target=handle_client, args=(conn, addr))
        t.start()
        print("active connections:", len(active_connections))


# start everything
start_server()